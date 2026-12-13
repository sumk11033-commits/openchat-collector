/**
 * 오픈카톡 수집기 — Cloudflare Worker + D1
 *
 * 엔드포인트
 *   GET  /health                                  인증 없음.  { ok: true }
 *   POST /ingest        Authorization: Bearer ...  { room, lines[] }  → 새 줄만 저장
 *   GET  /messages       Authorization: Bearer ...  ?room=&since_id=0&limit=200
 *   GET  /stats          Authorization: Bearer ...  방별 개수·최근 수집 시각
 *
 * 중복 방지 (v1.1.0 — D1 일일 쓰기 한도 방지)
 *   PC 는 30분마다 방 전체 대화(수천 줄)를 다시 올릴 수 있습니다. 그때마다
 *   INSERT OR IGNORE 로 전 줄을 쓰면 이미 있는 줄까지 D1 '행 쓰기'로 세어져
 *   무료 한도(10만 행/일)가 금방 바닥납니다. 그래서 저장 전에 먼저 확인합니다.
 *     ① 받은 줄의 해시를 모아, DB 에 이미 있는 해시를 SELECT(읽기)로 먼저 찾는다.
 *     ② 남은 '진짜 새 줄'만 INSERT 한다. (기존 대화 재전송 시 쓰기 0행)
 *   줄 자체의 중복은 line_hash UNIQUE 가 계속 막아 줍니다.
 *
 *   '최근 지점 이후만' 방식으로 줄이면, 같은 말(예: "ㅋㅋ")이 반복되는 방에서
 *   새 줄이 그 사이에 끼어 있을 때 조용히 빠질 수 있어 택하지 않았습니다.
 *   읽기는 무료 한도(5백만 행/일)에 크게 못 미치고, 쓰기는 정확히 0 이 됩니다.
 *
 * 하루 쓰기 상한 (v1.2.0 — 같은 계정의 다른 서비스 보호)
 *   D1 무료 한도(10만 행/일)는 Cloudflare 계정 전체에 걸립니다. 같은 계정의 단골꾹(주문 저장)이
 *   막히지 않도록, 이 Worker 는 하루(UTC) 쓰기를 DAILY_WRITE_CAP(기본 4만 행)까지만 씁니다.
 *     · write_usage 표에 날짜별로 쓴 행 수를 적어 둔다(그날 처음엔 오늘 저장된 줄 수로 시작값을 잡는다).
 *     · 쓴 행 수는 D1 이 알려 주는 meta.rows_written 으로 센다(새 줄 1개 ≈ 표·인덱스·번호표 4행).
 *     · 상한에 닿으면 들어갈 만큼만 저장하고 capped: true · deferred · retry_after 로 알린다.
 *       하나도 못 넣으면 429 daily_write_cap. PC 수집기는 다음 날(UTC)까지 보내기를 쉰다.
 */

const SERVICE = 'openchat-collector';
const VERSION = '1.2.0';

const MAX_ROOM_LEN = 200;
const MAX_LINE_LEN = 8000;
const MAX_LINES_PER_REQUEST = 2000;
const D1_BATCH_SIZE = 40; // D1 batch 한 번에 넣는 statement 수
const D1_MAX_PARAMS = 90; // D1 은 쿼리 하나에 바인딩 파라미터 100개까지 (여유를 둔다)
const DEFAULT_LIMIT = 200;
/** 하루(UTC) 이 Worker 가 쓸 수 있는 D1 행 수. 계정 전체 무료 한도 10만 행 중 나머지는 단골꾹 몫. */
const DAILY_WRITE_CAP = 40000;
/**
 * 새 줄 1개를 넣을 때 D1 이 세는 행 쓰기(어림): 표 1 + line_hash UNIQUE 1 + idx_messages_room_id 1
 * + AUTOINCREMENT 번호표(sqlite_sequence) 1. 실제 값은 D1 결과의 meta.rows_written 을 쓰고,
 * 이 값은 '몇 줄까지 넣어도 되나'를 미리 셀 때만 쓴다(넉넉하게).
 */
const ROWS_PER_LINE = 4;
/** 그날 처음 셀 때 이미 저장된 줄의 행 수 — 저장 시각 인덱스가 있던 때(+1)로 넉넉히 잡는다 */
const SEED_ROWS_PER_LINE = 5;
const MAX_LIMIT = 1000;

const CORS_HEADERS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Headers': 'Authorization, Content-Type',
  'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
  'Access-Control-Max-Age': '86400',
};

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store',
      ...CORS_HEADERS,
    },
  });
}

/** 문자열의 SHA-256 16진수 */
async function sha256Hex(text) {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  const bytes = new Uint8Array(digest);
  let out = '';
  for (let i = 0; i < bytes.length; i++) out += bytes[i].toString(16).padStart(2, '0');
  return out;
}

/** 길이·내용을 흘리지 않는 비교 */
function safeEqual(a, b) {
  if (typeof a !== 'string' || typeof b !== 'string') return false;
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

function bearerToken(request) {
  const header = request.headers.get('Authorization') || '';
  const match = header.match(/^Bearer\s+(.+)$/i);
  return match ? match[1].trim() : '';
}

function isAuthorized(request, env) {
  const expected = (env.INGEST_TOKEN || '').trim();
  if (!expected) return false;
  return safeEqual(bearerToken(request), expected);
}

/** 줄 → 해시. 방 이름을 같이 넣어 방끼리 같은 문장이 충돌하지 않게 한다. */
async function lineHash(room, line) {
  return sha256Hex(room + '\n' + line);
}

function intParam(value, fallback) {
  const n = parseInt(value, 10);
  return Number.isFinite(n) ? n : fallback;
}

/** 주어진 해시 중 DB 에 이미 있는 것만 Set 으로. 읽기만 하고 쓰지는 않는다. */
async function storedHashes(env, hashes) {
  const found = new Set();
  for (let i = 0; i < hashes.length; i += D1_MAX_PARAMS) {
    const chunk = hashes.slice(i, i + D1_MAX_PARAMS);
    const placeholders = chunk.map(() => '?').join(',');
    const { results } = await env.DB.prepare(
      `SELECT line_hash FROM messages WHERE line_hash IN (${placeholders})`
    )
      .bind(...chunk)
      .all();
    for (const row of results || []) {
      if (row && row.line_hash) found.add(row.line_hash);
    }
  }
  return found;
}

/** 오늘(UTC) 날짜 'YYYY-MM-DD' 와 다음 리셋까지 남은 초 */
function utcDay(nowIso) {
  return nowIso.slice(0, 10);
}

function secondsToNextUtcDay(nowMs) {
  const next = new Date(nowMs);
  next.setUTCHours(24, 0, 0, 0);
  return Math.max(1, Math.ceil((next.getTime() - nowMs) / 1000));
}

function writeCap(env) {
  const n = parseInt(env && env.DAILY_WRITE_CAP, 10);
  return Number.isFinite(n) && n >= 0 ? n : DAILY_WRITE_CAP;
}

/**
 * 오늘 이 Worker 가 쓴 D1 행 수. 그날 기록이 없으면(첫 요청·배포 직후) 오늘 저장된 줄 수로 시작값을 잡는다.
 * 시작값을 잡을 때만 messages 를 한 번 훑는다(하루 한 번 읽기).
 */
async function todayUsage(env, day) {
  const row = await env.DB.prepare('SELECT rows FROM write_usage WHERE day = ?').bind(day).first();
  if (row) return Number(row.rows) || 0;
  const counted = await env.DB.prepare('SELECT COUNT(*) AS count FROM messages WHERE collected_at >= ?')
    .bind(day + 'T00:00:00.000Z')
    .first();
  const seed = ((counted && Number(counted.count)) || 0) * SEED_ROWS_PER_LINE + 2; // +2: 이 기록 행 자체
  await env.DB.prepare('INSERT OR IGNORE INTO write_usage (day, rows) VALUES (?, ?)').bind(day, seed).run();
  const again = await env.DB.prepare('SELECT rows FROM write_usage WHERE day = ?').bind(day).first();
  return again ? Number(again.rows) || 0 : seed;
}

async function addUsage(env, day, rows) {
  if (!rows) return;
  await env.DB.prepare('UPDATE write_usage SET rows = rows + ? WHERE day = ?').bind(rows + 1, day).run(); // +1: 이 UPDATE
}

/** D1 결과 하나가 쓴 행 수. meta.rows_written 이 있으면 그 값, 없으면 새 줄 수 × ROWS_PER_LINE */
function rowsWrittenOf(result) {
  const meta = (result && result.meta) || {};
  if (typeof meta.rows_written === 'number') return meta.rows_written;
  return (meta.changes || 0) * ROWS_PER_LINE;
}

function isConstraintError(error) {
  const text = String((error && error.message) || error || '');
  return /UNIQUE constraint failed/i.test(text);
}

/** POST /ingest */
async function handleIngest(request, env) {
  let body;
  try {
    body = await request.json();
  } catch {
    return json({ ok: false, error: 'invalid_json' }, 400);
  }
  if (!body || typeof body !== 'object') return json({ ok: false, error: 'invalid_body' }, 400);

  const room = String(body.room ?? '').trim();
  if (!room) return json({ ok: false, error: 'room_required' }, 400);
  if (room.length > MAX_ROOM_LEN) return json({ ok: false, error: 'room_too_long', max: MAX_ROOM_LEN }, 400);

  const rawLines = body.lines;
  if (!Array.isArray(rawLines)) return json({ ok: false, error: 'lines_required' }, 400);
  if (rawLines.length > MAX_LINES_PER_REQUEST) {
    return json({ ok: false, error: 'too_many_lines', max: MAX_LINES_PER_REQUEST, received: rawLines.length }, 413);
  }

  // 문자열만 남기고, 과도하게 긴 줄은 자른다.
  const lines = [];
  for (const item of rawLines) {
    if (typeof item !== 'string') continue;
    const line = item.length > MAX_LINE_LEN ? item.slice(0, MAX_LINE_LEN) : item;
    if (line.trim() === '') continue; // 빈 줄은 저장하지 않는다
    lines.push(line);
  }
  if (lines.length === 0) {
    return json({ ok: true, received: rawLines.length, unique: 0, inserted: 0, skipped_existing: 0 });
  }

  const now = new Date().toISOString();
  const seen = new Set();
  const rows = [];
  for (const line of lines) {
    const hash = await lineHash(room, line);
    if (seen.has(hash)) continue; // 같은 요청 안의 중복
    seen.add(hash);
    rows.push({ hash, line });
  }

  // ① 받은 줄 중 DB 에 이미 있는 해시를 읽기로 먼저 걸러낸다.
  //    (기존 대화를 다시 올려도 이 단계에서 전부 걸러져 D1 에 쓰지 않는다)
  const alreadyStored = await storedHashes(env, rows.map((row) => row.hash));
  const newRows = rows.filter((row) => !alreadyStored.has(row.hash));

  if (newRows.length === 0) {
    return json({
      ok: true,
      received: rawLines.length,
      unique: rows.length,
      inserted: 0,
      skipped_existing: rows.length,
      room,
      collected_at: now,
    });
  }

  // ② 하루 쓰기 상한(DAILY_WRITE_CAP) 안에서 들어갈 만큼만 넣는다.
  const nowMs = Date.parse(now);
  const day = utcDay(now);
  const cap = writeCap(env);
  const used = await todayUsage(env, day);
  const linesAllowed = Math.max(0, Math.floor((cap - used) / ROWS_PER_LINE));
  const retryAfter = secondsToNextUtcDay(nowMs);
  if (linesAllowed === 0) {
    return json(
      {
        ok: false,
        error: 'daily_write_cap',
        message: '오늘(UTC) 쓰기 상한에 닿아 저장을 쉽니다. 다음 날 다시 보내 주세요.',
        cap,
        used,
        deferred: newRows.length,
        skipped_existing: rows.length - newRows.length,
        retry_after: retryAfter,
      },
      429
    );
  }
  const toInsert = newRows.slice(0, linesAllowed);
  const deferred = newRows.length - toInsert.length;

  // ③ 진짜 새 줄만 INSERT. 경합이 나도 UNIQUE 가 막도록 OR IGNORE 는 그대로 둔다.
  let inserted = 0;
  let raced = 0;
  let written = 0;
  for (let i = 0; i < toInsert.length; i += D1_BATCH_SIZE) {
    const slice = toInsert.slice(i, i + D1_BATCH_SIZE);
    const statements = slice.map((row) =>
      env.DB.prepare(
        'INSERT OR IGNORE INTO messages (room, line_hash, content, collected_at) VALUES (?, ?, ?, ?)'
      ).bind(room, row.hash, row.line, now)
    );
    let results;
    try {
      results = await env.DB.batch(statements);
    } catch (error) {
      // 같은 줄이 동시에 들어와 UNIQUE 에 걸린 경우: 이미 저장된 것이므로 실패로 보지 않는다.
      if (!isConstraintError(error)) {
        await addUsage(env, day, written);
        throw error;
      }
      raced += slice.length;
      continue;
    }
    for (const result of results) {
      inserted += (result && result.meta && result.meta.changes) || 0;
      written += rowsWrittenOf(result);
    }
  }
  await addUsage(env, day, written);

  return json({
    ok: true,
    received: rawLines.length,
    unique: rows.length,
    inserted,
    skipped_existing: rows.length - newRows.length,
    ...(raced ? { raced } : {}),
    ...(deferred ? { capped: true, deferred, retry_after: retryAfter } : {}),
    write_usage: { day, cap, used: used + written + (written ? 1 : 0) },
    room,
    collected_at: now,
  });
}

/** GET /messages */
async function handleMessages(url, env) {
  const room = (url.searchParams.get('room') || '').trim();
  const sinceId = Math.max(0, intParam(url.searchParams.get('since_id'), 0));
  let limit = intParam(url.searchParams.get('limit'), DEFAULT_LIMIT);
  if (limit < 1) limit = 1;
  if (limit > MAX_LIMIT) limit = MAX_LIMIT;

  let sql = 'SELECT id, room, content, collected_at FROM messages WHERE id > ?';
  const params = [sinceId];
  if (room) {
    sql += ' AND room = ?';
    params.push(room);
  }
  sql += ' ORDER BY id ASC LIMIT ?';
  params.push(limit);

  const { results } = await env.DB.prepare(sql).bind(...params).all();
  const messages = results || [];
  const lastId = messages.length ? messages[messages.length - 1].id : sinceId;
  return json({ ok: true, room: room || null, since_id: sinceId, count: messages.length, messages, last_id: lastId });
}

/** GET /stats */
async function handleStats(env) {
  const perRoom = await env.DB.prepare(
    `SELECT room,
            COUNT(*)              AS count,
            MAX(id)               AS last_id,
            MAX(collected_at)     AS last_collected_at
       FROM messages
      GROUP BY room
      ORDER BY count DESC`
  ).all();
  // 저장 시각 인덱스를 뺐으므로(v1.2.0) 최근 시각은 가장 최근 id 의 줄에서 읽는다(id 는 들어온 순서).
  const total = await env.DB.prepare(
    'SELECT COUNT(*) AS count, MAX(id) AS last_id, (SELECT collected_at FROM messages ORDER BY id DESC LIMIT 1) AS last_collected_at FROM messages'
  ).first();

  return json({
    ok: true,
    total_messages: (total && total.count) || 0,
    last_collected_at: (total && total.last_collected_at) || null,
    last_id: (total && total.last_id) || 0,
    rooms: perRoom.results || [],
  });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname.replace(/\/+$/, '') || '/';

    if (request.method === 'OPTIONS') {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    // 인증 없이 확인용
    if (path === '/health' && (request.method === 'GET' || request.method === 'HEAD')) {
      return json({ ok: true, service: SERVICE, version: VERSION, time: new Date().toISOString() });
    }

    if (path === '/' && request.method === 'GET') {
      return json({
        ok: true,
        service: SERVICE,
        version: VERSION,
        endpoints: ['GET /health', 'POST /ingest', 'GET /messages', 'GET /stats'],
      });
    }

    const known = path === '/ingest' || path === '/messages' || path === '/stats';
    if (!known) return json({ ok: false, error: 'not_found', path }, 404);

    if (!(env.INGEST_TOKEN || '').trim()) {
      return json({ ok: false, error: 'ingest_token_not_configured', hint: 'wrangler secret put INGEST_TOKEN' }, 500);
    }
    if (!isAuthorized(request, env)) {
      return json({ ok: false, error: 'unauthorized' }, 401);
    }

    try {
      if (path === '/ingest') {
        if (request.method !== 'POST') return json({ ok: false, error: 'method_not_allowed' }, 405);
        return await handleIngest(request, env);
      }
      if (request.method !== 'GET') return json({ ok: false, error: 'method_not_allowed' }, 405);
      if (path === '/messages') return await handleMessages(url, env);
      return await handleStats(env);
    } catch (error) {
      return json({ ok: false, error: 'internal_error', message: String((error && error.message) || error) }, 500);
    }
  },
};

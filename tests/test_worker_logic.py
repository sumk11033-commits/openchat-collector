#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Worker(src/index.js) 로직 로컬 검증 하네스.
Node 가 없는 환경에서 quickjs 로 index.js 를 실행해, mock D1 로 엔드포인트 동작을 확인한다.
(실제 D1·Cloudflare 배포 검증은 GitHub Actions 의 smoke test 가 담당)
"""
import json
import sys
from pathlib import Path

# CI(Windows 러너)의 cp1252 콘솔에서도 한국어 출력이 깨지거나 멈추지 않게
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

try:
    import quickjs
except ImportError:  # quickjs 가 없으면 건너뜀 (CI 에서는 설치함)
    print("quickjs 가 없어 건너뜁니다: pip install quickjs")
    raise SystemExit(0)

WORKER = str(Path(__file__).resolve().parents[1] / "worker" / "src" / "index.js")

POLYFILL = r"""
// ---------- SHA-256 (pure JS) ----------
function __sha256bytes(bytes) {
  var K = [0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
           0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
           0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
           0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
           0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
           0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
           0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
           0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];
  var H = [0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
  var l = bytes.length;
  var total = Math.ceil((l + 9) / 64) * 64;
  var m = new Uint8Array(total);
  m.set(bytes);
  m[l] = 0x80;
  var bitLen = l * 8;
  var dv = new DataView(m.buffer);
  dv.setUint32(total - 4, bitLen >>> 0, false);
  dv.setUint32(total - 8, Math.floor(bitLen / 4294967296), false);
  var w = new Uint32Array(64);
  function rotr(x, n) { return (x >>> n) | (x << (32 - n)); }
  for (var off = 0; off < total; off += 64) {
    for (var i = 0; i < 16; i++) w[i] = dv.getUint32(off + i * 4, false);
    for (var i = 16; i < 64; i++) {
      var s0 = rotr(w[i-15],7) ^ rotr(w[i-15],18) ^ (w[i-15] >>> 3);
      var s1 = rotr(w[i-2],17) ^ rotr(w[i-2],19) ^ (w[i-2] >>> 10);
      w[i] = (w[i-16] + s0 + w[i-7] + s1) >>> 0;
    }
    var a=H[0],b=H[1],c=H[2],d=H[3],e=H[4],f=H[5],g=H[6],h=H[7];
    for (var i = 0; i < 64; i++) {
      var S1 = rotr(e,6) ^ rotr(e,11) ^ rotr(e,25);
      var ch = (e & f) ^ ((~e) & g);
      var t1 = (h + S1 + ch + K[i] + w[i]) >>> 0;
      var S0 = rotr(a,2) ^ rotr(a,13) ^ rotr(a,22);
      var maj = (a & b) ^ (a & c) ^ (b & c);
      var t2 = (S0 + maj) >>> 0;
      h=g; g=f; f=e; e=(d+t1)>>>0; d=c; c=b; b=a; a=(t1+t2)>>>0;
    }
    H[0]=(H[0]+a)>>>0; H[1]=(H[1]+b)>>>0; H[2]=(H[2]+c)>>>0; H[3]=(H[3]+d)>>>0;
    H[4]=(H[4]+e)>>>0; H[5]=(H[5]+f)>>>0; H[6]=(H[6]+g)>>>0; H[7]=(H[7]+h)>>>0;
  }
  var out = new Uint8Array(32);
  var odv = new DataView(out.buffer);
  for (var i = 0; i < 8; i++) odv.setUint32(i * 4, H[i], false);
  return out;
}

globalThis.TextEncoder = class {
  encode(str) {
    var out = [];
    for (var i = 0; i < str.length; i++) {
      var c = str.codePointAt(i);
      if (c > 0xFFFF) i++;
      if (c < 0x80) out.push(c);
      else if (c < 0x800) out.push(0xC0 | (c >> 6), 0x80 | (c & 63));
      else if (c < 0x10000) out.push(0xE0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
      else out.push(0xF0 | (c >> 18), 0x80 | ((c >> 12) & 63), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
    }
    return new Uint8Array(out);
  }
};
globalThis.TextDecoder = class {
  decode(bytes) {
    var s = '';
    for (var i = 0; i < bytes.length; ) {
      var b = bytes[i];
      if (b < 0x80) { s += String.fromCharCode(b); i++; }
      else if ((b & 0xE0) === 0xC0) { s += String.fromCharCode(((b & 31) << 6) | (bytes[i+1] & 63)); i += 2; }
      else if ((b & 0xF0) === 0xE0) { s += String.fromCharCode(((b & 15) << 12) | ((bytes[i+1] & 63) << 6) | (bytes[i+2] & 63)); i += 3; }
      else { var cp = ((b & 7) << 18) | ((bytes[i+1] & 63) << 12) | ((bytes[i+2] & 63) << 6) | (bytes[i+3] & 63); cp -= 0x10000; s += String.fromCharCode(0xD800 + (cp >> 10), 0xDC00 + (cp & 1023)); i += 4; }
    }
    return s;
  }
};

globalThis.crypto = { subtle: { digest: async function (alg, data) {
  return __sha256bytes(data).buffer;
} } };

globalThis.Headers = class {
  constructor(init) { this._h = {}; if (init) for (var k in init) this._h[k.toLowerCase()] = init[k]; }
  get(k) { var v = this._h[String(k).toLowerCase()]; return v === undefined ? null : v; }
};
globalThis.Response = class {
  constructor(body, opts) {
    opts = opts || {};
    this._body = body == null ? '' : body;
    this.status = opts.status === undefined ? 200 : opts.status;
    this.headers = new Headers(opts.headers);
  }
  async json() { return JSON.parse(this._body); }
  async text() { return this._body; }
};
globalThis.URLSearchParams = class {
  constructor(qs) {
    this._m = {};
    var q = String(qs || '').replace(/^\?/, '');
    if (q) q.split('&').forEach(function (pair) {
      if (!pair) return;
      var idx = pair.indexOf('=');
      var k = idx < 0 ? pair : pair.slice(0, idx);
      var v = idx < 0 ? '' : pair.slice(idx + 1);
      this._m[decodeURIComponent(k)] = decodeURIComponent(v);
    }, this);
  }
  get(k) { var v = this._m[k]; return v === undefined ? null : v; }
};
globalThis.URL = class {
  constructor(href) {
    var m = String(href).match(/^([a-z]+):\/\/([^\/?#]+)([^?#]*)(\?[^#]*)?/i);
    this.protocol = m ? m[1] + ':' : '';
    this.host = m ? m[2] : '';
    this.pathname = m ? (m[3] || '/') : '/';
    this.search = m && m[4] ? m[4] : '';
    this.searchParams = new URLSearchParams(this.search);
  }
};

// ---------- 테스트용 가짜 D1 ----------
function makeDB() {
  var rows = [];
  var nextId = 1;
  // D1 이 세는 '행 쓰기'를 흉내 낸다: INSERT 문을 몇 번 실행했는지(insertCalls),
  // 그중 실제로 새 행이 들어간 수(rowsWritten).
  var stats = { insertCalls: 0, rowsWritten: 0 };
  // v1.2.0: 날짜별 쓰기 기록(write_usage)
  var usage = {};
  function insert(sql, args) {
    if (/INSERT OR IGNORE INTO write_usage/i.test(sql)) {
      if (usage[args[0]] === undefined) { usage[args[0]] = args[1]; return 1; }
      return 0;
    }
    if (/UPDATE write_usage SET rows = rows \+ \? WHERE day = \?/i.test(sql)) {
      if (usage[args[1]] === undefined) return 0;
      usage[args[1]] += args[0];
      return 1;
    }
    if (!/INSERT OR IGNORE INTO messages/i.test(sql)) throw new Error('unexpected insert sql: ' + sql);
    stats.insertCalls++;
    var room = args[0], hash = args[1], content = args[2], at = args[3];
    for (var i = 0; i < rows.length; i++) if (rows[i].line_hash === hash) return 0;
    stats.rowsWritten++;
    rows.push({ id: nextId++, room: room, line_hash: hash, content: content, collected_at: at });
    return 1;
  }
  function select(sql, args) {
    if (/SELECT rows FROM write_usage WHERE day = \?/i.test(sql)) {
      return { results: usage[args[0]] === undefined ? [] : [{ rows: usage[args[0]] }] };
    }
    if (/COUNT\(\*\) AS count FROM messages WHERE collected_at >= \?/i.test(sql)) {
      return { results: [{ count: rows.filter(function (r) { return r.collected_at >= args[0]; }).length }] };
    }
    // v1.1.0: 받은 해시 중 이미 저장된 것만 읽기
    if (/line_hash IN \(/i.test(sql)) {
      var want = {};
      args.forEach(function (h) { want[h] = true; });
      return {
        results: rows.filter(function (r) { return want[r.line_hash]; }).map(function (r) { return { line_hash: r.line_hash }; }),
      };
    }
    if (/GROUP BY room/.test(sql)) {
      var map = {};
      rows.forEach(function (r) {
        var e = map[r.room];
        if (!e) { e = map[r.room] = { room: r.room, count: 0, last_id: 0, last_collected_at: null }; }
        e.count++;
        if (r.id > e.last_id) e.last_id = r.id;
        if (!e.last_collected_at || r.collected_at > e.last_collected_at) e.last_collected_at = r.collected_at;
      });
      var out = Object.keys(map).map(function (k) { return map[k]; });
      out.sort(function (a, b) { return b.count - a.count; });
      return { results: out };
    }
    if (/COUNT\(\*\) AS count, MAX\(id\) AS last_id, \(SELECT collected_at/.test(sql)) {
      var lastId = 0, lastAt = null;
      rows.forEach(function (r) { if (r.id > lastId) lastId = r.id; if (!lastAt || r.collected_at > lastAt) lastAt = r.collected_at; });
      return { results: [{ count: rows.length, last_collected_at: lastAt, last_id: lastId }] };
    }
    var sinceId = args[0];
    var room = null, limit = 200, ai = 1;
    if (/AND room = \?/.test(sql)) { room = args[1]; ai = 2; }
    limit = args[ai];
    var picked = rows.filter(function (r) { return r.id > sinceId && (room === null || r.room === room); })
      .sort(function (a, b) { return a.id - b.id; })
      .slice(0, limit)
      .map(function (r) { return { id: r.id, room: r.room, content: r.content, collected_at: r.collected_at }; });
    return { results: picked };
  }
  return {
    rows: rows,
    stats: stats,
    usage: usage,
    prepare: function (sql) {
      var st = {
        sql: sql, args: [],
        bind: function () { st.args = Array.prototype.slice.call(arguments); return st; },
        all: async function () { return select(st.sql, st.args); },
        first: async function () { return select(st.sql, st.args).results[0] || null; },
        run: async function () { return { meta: { changes: insert(st.sql, st.args) } }; }
      };
      return st;
    },
    batch: async function (stmts) {
      return stmts.map(function (st) { return { meta: { changes: insert(st.sql, st.args) } }; });
    }
  };
}

function makeRequest(url, opts) {
  opts = opts || {};
  var headers = new Headers(opts.headers || {});
  return {
    url: url,
    method: opts.method || 'GET',
    headers: { get: function (k) { return headers.get(k); } },
    json: async function () { return JSON.parse(opts.body); }
  };
}
globalThis.__makeRequest = makeRequest;
globalThis.__makeDB = makeDB;
"""

TEST = r"""
var out = [];
function check(name, cond, detail) { out.push({ name: name, ok: !!cond, detail: detail === undefined ? null : detail }); }

async function run() {
  var DB = makeDB();
  var env = { DB: DB, INGEST_TOKEN: 'tok-123' };
  var auth = { Authorization: 'Bearer tok-123' };

  var r = await __worker.fetch(makeRequest('https://x.workers.dev/health'), env);
  var j = await r.json();
  check('GET /health (인증 없음) 200 ok', r.status === 200 && j.ok === true, j);

  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', body: JSON.stringify({ room: 'r1', lines: ['a'] }) }), env);
  check('POST /ingest 토큰 없음 → 401', r.status === 401 && (await r.json()).error === 'unauthorized', r.status);

  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: { Authorization: 'Bearer wrong' }, body: JSON.stringify({ room: 'r1', lines: ['a'] }) }), env);
  check('POST /ingest 틀린 토큰 → 401', r.status === 401, r.status);

  var lines = ['2026-12-09 10:00:00, 김지훈 : 안녕하세요', '2026-12-09 10:01:00, 이웃 : 네 반갑습니다', '2026-12-09 10:02:00, 김지훈 : 오늘 날씨 좋네요'];
  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: JSON.stringify({ room: 'r1', lines: lines }) }), env);
  j = await r.json();
  check('POST /ingest 3줄 → inserted 3', r.status === 200 && j.ok && j.received === 3 && j.inserted === 3, j);

  var callsBefore = DB.stats.insertCalls;
  var writtenBefore = DB.stats.rowsWritten;
  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: JSON.stringify({ room: 'r1', lines: lines }) }), env);
  j = await r.json();
  check('같은 줄 재전송 → inserted 0 (중복 차단)', j.inserted === 0 && j.unique === 3, j);
  check(
    '같은 줄 재전송 → D1 INSERT 실행 0회 (쓰기 한도 방지)',
    DB.stats.insertCalls === callsBefore && DB.stats.rowsWritten === writtenBefore && j.skipped_existing === 3,
    { insertCalls: DB.stats.insertCalls - callsBefore, skipped_existing: j.skipped_existing }
  );

  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: JSON.stringify({ room: 'r2', lines: lines }) }), env);
  j = await r.json();
  check('다른 방 같은 문장 → inserted 3 (방별 분리)', j.inserted === 3, j);

  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: JSON.stringify({ room: 'r1', lines: ['네', '네', '네', '  ', 123] }) }), env);
  j = await r.json();
  check('한 요청 안 중복·빈 줄·비문자열 처리 → inserted 1', j.inserted === 1, j);

  r = await __worker.fetch(makeRequest('https://x.workers.dev/messages', { headers: auth }), env);
  j = await r.json();
  check('GET /messages 전체 7건, last_id', j.count === 7 && j.last_id === 7, j.count);

  r = await __worker.fetch(makeRequest('https://x.workers.dev/messages?room=r1&since_id=3&limit=2', { headers: auth }), env);
  j = await r.json();
  check('GET /messages 방·since_id·limit 필터 (r1, id>3 → id 7 한 건)', j.count === 1 && j.messages[0].id === 7 && j.messages[0].room === 'r1', j);

  r = await __worker.fetch(makeRequest('https://x.workers.dev/stats', { headers: auth }), env);
  j = await r.json();
  check('GET /stats 방별 개수·최근 시각', j.total_messages === 7 && j.rooms.length === 2 && j.rooms[0].count === 4 && !!j.last_collected_at, j);

  var many = [];
  for (var i = 0; i < 130; i++) many.push('줄 ' + i);
  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: JSON.stringify({ room: 'big', lines: many }) }), env);
  j = await r.json();
  check('130줄 배치(40개씩 batch) → inserted 130', j.inserted === 130, { inserted: j.inserted, rows: DB.rows.length });

  // v1.1.0: PC 가 방 전체 대화를 다시 올려도 이미 있는 줄은 D1 에 쓰지 않고, 뒤에 붙은 새 줄만 저장
  var base = ['앵커 1', '앵커 2', '앵커 3'];
  await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: JSON.stringify({ room: 'anchor', lines: base }) }), env);

  callsBefore = DB.stats.insertCalls;
  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: JSON.stringify({ room: 'anchor', lines: base.concat(['앵커 4']) }) }), env);
  j = await r.json();
  check(
    '기존 대화 + 새 줄 1개 → INSERT 1회(새 줄만)',
    j.inserted === 1 && j.skipped_existing === 3 && DB.stats.insertCalls - callsBefore === 1,
    { inserted: j.inserted, skipped_existing: j.skipped_existing, insertCalls: DB.stats.insertCalls - callsBefore }
  );

  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: JSON.stringify({ room: 'anchor', lines: base.concat(['앵커 4', '앵커 5']) }) }), env);
  j = await r.json();
  check('이미 보낸 새 줄까지 다시 보내면 그것도 쓰지 않음', j.inserted === 1 && j.skipped_existing === 4, j);

  // 기준점(마지막 저장 줄)이 창에 없게 앞부분이 잘린 경우: 그래도 있는 줄은 읽기로 걸러 쓰지 않는다
  callsBefore = DB.stats.insertCalls;
  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: JSON.stringify({ room: 'anchor', lines: ['앵커 1', '앵커 9'] }) }), env);
  j = await r.json();
  check(
    '기준점이 없는 창(앞이 잘림) → 있는 줄은 건너뛰고 새 줄만 INSERT 1회',
    j.inserted === 1 && j.skipped_existing === 1 && DB.stats.insertCalls - callsBefore === 1,
    { inserted: j.inserted, skipped_existing: j.skipped_existing, insertCalls: DB.stats.insertCalls - callsBefore }
  );

  callsBefore = DB.stats.insertCalls;
  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: JSON.stringify({ room: 'anchor', lines: base.concat(['앵커 4', '앵커 5', '앵커 9']) }) }), env);
  j = await r.json();
  check(
    '방 전체 재전송(앞에 새 줄 없음) → INSERT 0회',
    j.inserted === 0 && j.skipped_existing === 6 && DB.stats.insertCalls === callsBefore,
    { inserted: j.inserted, insertCalls: DB.stats.insertCalls - callsBefore }
  );

  // 같은 말이 반복되는 방에서 새 줄이 그 사이에 꼈을 때도 빠뜨리지 않는다
  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: JSON.stringify({ room: 'anchor', lines: ['앵커 1', '사이에 낀 새 줄', '앵커 2', '앵커 3'] }) }), env);
  j = await r.json();
  check('반복되는 줄 사이에 낀 새 줄 → inserted 1', j.inserted === 1 && j.skipped_existing === 3, j);

  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: 'not-json' }), env);
  check('잘못된 JSON → 400', r.status === 400, r.status);

  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: JSON.stringify({ lines: ['x'] }) }), env);
  check('room 없음 → 400', r.status === 400, r.status);

  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'GET', headers: auth }), env);
  check('POST 아닌 /ingest → 405', r.status === 405, r.status);

  r = await __worker.fetch(makeRequest('https://x.workers.dev/nope', { headers: auth }), env);
  check('없는 경로 → 404', r.status === 404, r.status);

  r = await __worker.fetch(makeRequest('https://x.workers.dev/health', { headers: auth }), { DB: DB, INGEST_TOKEN: '' });
  check('/health 는 토큰 미설정이어도 200', r.status === 200, r.status);
  r = await __worker.fetch(makeRequest('https://x.workers.dev/stats', { headers: auth }), { DB: DB, INGEST_TOKEN: '' });
  j = await r.json();
  check('토큰 미설정 시 /stats → 500 안내', r.status === 500 && j.error === 'ingest_token_not_configured', j);

  // ---------- v1.2.0: 하루 쓰기 상한 ----------
  r = await __worker.fetch(makeRequest('https://x.workers.dev/health'), env);
  j = await r.json();
  check('Worker 버전 1.2.0', j.version === '1.2.0', j);

  // 새 D1: 상한 = 시작값(2) + 줄 3개 × 4행 = 14 → 3줄만 들어가고 나머지는 미룸
  var DB2 = makeDB();
  var env2 = { DB: DB2, INGEST_TOKEN: 'tok-123', DAILY_WRITE_CAP: '14' };
  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: JSON.stringify({ room: 'cap', lines: ['c1', 'c2', 'c3', 'c4', 'c5'] }) }), env2);
  j = await r.json();
  check(
    '상한에 걸리면 들어갈 만큼만 저장하고 나머지는 미룸(capped)',
    r.status === 200 && j.inserted === 3 && j.capped === true && j.deferred === 2 && j.retry_after > 0 && DB2.rows.length === 3,
    j
  );
  var today = Object.keys(DB2.usage)[0];
  check('쓴 행 수를 write_usage 에 기록', !!today && DB2.usage[today] === 2 + 12 + 1, DB2.usage);

  var callsBefore2 = DB2.stats.insertCalls;
  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: JSON.stringify({ room: 'cap', lines: ['c1', 'c2', 'c3', 'c4', 'c5'] }) }), env2);
  j = await r.json();
  check(
    '상한을 다 쓰면 429 daily_write_cap, 아무것도 쓰지 않음',
    r.status === 429 && j.error === 'daily_write_cap' && j.deferred === 2 && j.skipped_existing === 3 && DB2.stats.insertCalls === callsBefore2 && j.retry_after > 0,
    j
  );

  var usageBefore = DB2.usage[today];
  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: JSON.stringify({ room: 'cap', lines: ['c1', 'c2'] }) }), env2);
  j = await r.json();
  check('상한에 걸려도 이미 있는 줄 재전송은 200 (쓰기 없음)', r.status === 200 && j.inserted === 0 && DB2.usage[today] === usageBefore, j);

  // 오늘 이미 저장된 줄이 있으면(배포 전 쓰기) 그만큼 시작값을 잡는다: 2줄 × 5 + 2 = 12
  var DB3 = makeDB();
  var nowIso = new Date().toISOString();
  DB3.rows.push({ id: 1, room: 'old', line_hash: 'h1', content: 'x', collected_at: nowIso });
  DB3.rows.push({ id: 2, room: 'old', line_hash: 'h2', content: 'y', collected_at: nowIso });
  var env3 = { DB: DB3, INGEST_TOKEN: 'tok-123', DAILY_WRITE_CAP: '20' };
  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: JSON.stringify({ room: 'cap', lines: ['d1', 'd2', 'd3'] }) }), env3);
  j = await r.json();
  check('오늘 이미 쓴 줄을 시작값에 반영 (남은 8행 → 2줄만)', j.inserted === 2 && j.deferred === 1 && j.write_usage.used >= 12, j);

  // 기본 상한은 4만 행
  r = await __worker.fetch(makeRequest('https://x.workers.dev/ingest', { method: 'POST', headers: auth, body: JSON.stringify({ room: 'cap', lines: ['e1'] }) }), env);
  j = await r.json();
  check('기본 상한 40000', j.write_usage && j.write_usage.cap === 40000 && !j.capped, j.write_usage);
}
"""

runner = """
var __results = null;
run().then(function () { __results = out; }).catch(function (e) { __results = [{ name: 'EXCEPTION', ok: false, detail: String(e && e.stack || e) }]; });
"""


def main():
    src = open(WORKER, encoding="utf-8").read()
    if "export default" not in src:
        print("export default 없음")
        return 1
    src_js = src.replace("export default", "globalThis.__worker =")
    ctx = quickjs.Context()
    ctx.eval(POLYFILL)
    ctx.eval("var __worker = null;")
    try:
        ctx.eval(src_js)
    except Exception as e:  # noqa: BLE001
        print("SYNTAX/RUNTIME ERROR loading index.js:\n", e)
        return 1
    ctx.eval(TEST)
    ctx.eval(runner)
    # Promise 체인이 끝날 때까지 마이크로태스크를 돌린다
    for _ in range(2000):
        if ctx.eval("__results !== null"):
            break
        if not ctx.execute_pending_job():
            break
    raw = ctx.eval("JSON.stringify(__results)")
    results = json.loads(raw) if raw else []
    ok = 0
    for item in results:
        mark = "PASS" if item["ok"] else "FAIL"
        print(f"[{mark}] {item['name']}")
        if not item["ok"]:
            print("        detail:", json.dumps(item["detail"], ensure_ascii=False)[:400])
        ok += 1 if item["ok"] else 0
    print(f"\n{ok}/{len(results)} 통과")
    return 0 if ok == len(results) and results else 1


if __name__ == "__main__":
    sys.exit(main())

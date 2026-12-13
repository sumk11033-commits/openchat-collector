-- 오픈카톡 수집기 D1 스키마
-- 여러 번 실행해도 안전합니다(CREATE ... IF NOT EXISTS).
--
-- Worker v1.1.0 은 저장 전에 "이미 있는 줄"을 먼저 확인합니다(D1 일일 쓰기 한도 방지).
--   · idx_messages_room_id  → 방별 마지막 저장 지점(기준점) 찾기: WHERE room = ? ORDER BY id DESC LIMIT 1
--   · line_hash UNIQUE      → 후보 줄이 이미 저장됐는지 확인: WHERE line_hash IN (...)
-- 그래서 스키마를 바꿀 필요는 없고, 이 두 인덱스가 그대로 쓰입니다.
--
-- Worker v1.2.0 (D1 쓰기 줄이기)
--   · idx_messages_collected_at 을 뺍니다. 어떤 조회도 이 인덱스를 쓰지 않는데, 새 줄마다
--     인덱스 행 1개를 더 써서(새 줄마다 1행씩 더) 하루 쓰기 한도를 갉아먹었습니다.
--   · write_usage: Worker 가 하루(UTC) 쓴 행 수를 세어 DAILY_WRITE_CAP 을 넘지 않게 합니다.

CREATE TABLE IF NOT EXISTS messages (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  room          TEXT NOT NULL,
  line_hash     TEXT NOT NULL UNIQUE,
  content       TEXT NOT NULL,
  collected_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_room_id ON messages (room, id);
-- v1.2.0: 쓰지 않는 저장 시각 인덱스 제거(데이터는 그대로, 인덱스만 지움)
DROP INDEX IF EXISTS idx_messages_collected_at;

CREATE TABLE IF NOT EXISTS write_usage (
  day   TEXT PRIMARY KEY,           -- UTC 날짜 'YYYY-MM-DD'
  rows  INTEGER NOT NULL DEFAULT 0  -- 그날 이 Worker 가 쓴 D1 행 수(어림)
);

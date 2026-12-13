-- 오픈카톡 수집기 D1 스키마
-- 여러 번 실행해도 안전합니다(CREATE ... IF NOT EXISTS).
--
-- Worker v1.1.0 은 저장 전에 "이미 있는 줄"을 먼저 확인합니다(D1 일일 쓰기 한도 방지).
--   · idx_messages_room_id  → 방별 마지막 저장 지점(기준점) 찾기: WHERE room = ? ORDER BY id DESC LIMIT 1
--   · line_hash UNIQUE      → 후보 줄이 이미 저장됐는지 확인: WHERE line_hash IN (...)
-- 그래서 스키마를 바꿀 필요는 없고, 이 두 인덱스가 그대로 쓰입니다.

CREATE TABLE IF NOT EXISTS messages (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  room          TEXT NOT NULL,
  line_hash     TEXT NOT NULL UNIQUE,
  content       TEXT NOT NULL,
  collected_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_room_id ON messages (room, id);
CREATE INDEX IF NOT EXISTS idx_messages_collected_at ON messages (collected_at);

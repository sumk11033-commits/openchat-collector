-- 오픈카톡 수집기 D1 스키마
-- 여러 번 실행해도 안전합니다(CREATE ... IF NOT EXISTS).

CREATE TABLE IF NOT EXISTS messages (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  room          TEXT NOT NULL,
  line_hash     TEXT NOT NULL UNIQUE,
  content       TEXT NOT NULL,
  collected_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_room_id ON messages (room, id);
CREATE INDEX IF NOT EXISTS idx_messages_collected_at ON messages (collected_at);

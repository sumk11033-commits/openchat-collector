#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_once 흐름 검증: Windows API·카카오톡·네트워크를 가짜로 바꿔
'새 줄만 골라 나눠 보내고, 상태를 맞게 남기는지' 를 확인한다.
"""
import json
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pc-agent"))
import collector as C  # noqa: E402

# CI(Windows 러너)의 cp1252 콘솔에서도 한국어 출력이 깨지거나 멈추지 않게
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

results = []


def check(name, cond, detail=None):
    results.append((name, bool(cond), detail))


# ---- 가짜 requests 모듈
calls = []


class FakeResponse:
    def __init__(self, payload):
        self.status_code = 200
        self.text = json.dumps(payload)
        self._payload = payload

    def json(self):
        return self._payload


def fake_post(url, json=None, headers=None, timeout=None):  # noqa: A002
    calls.append({"url": url, "lines": list(json["lines"]), "room": json["room"], "headers": headers})
    return FakeResponse({"ok": True, "received": len(json["lines"]), "inserted": len(json["lines"])})


fake_requests = types.ModuleType("requests")
fake_requests.post = fake_post
fake_requests.get = lambda *a, **k: FakeResponse({"ok": True})
fake_requests.__version__ = "fake"
sys.modules["requests"] = fake_requests

# ---- Windows 환경 가짜로
C.IS_WINDOWS = True
C.is_session_locked = lambda: False
C.wait_until_idle = lambda *a, **k: True
FAKE_WINDOW = C.WinInfo(
    hwnd=1234,
    title="서충주 신도시 대화방 (2)",
    class_name="EVA_Window_Dblclk",
    pid=99,
    process="KakaoTalk.exe",
    minimized=False,
)
C.enum_windows = lambda: [FAKE_WINDOW]
C.list_kakao_windows = lambda: [FAKE_WINDOW]

chat_lines = [f"2026-12-09 10:00:{i:02d}, 이웃 : 메시지 {i}" for i in range(0, 60, 1)]
exported = {"lines": chat_lines, "exports": 0}


def fake_export(cfg, win, room_label=""):
    exported["exports"] += 1
    path = Path(cfg["_export_file"])
    path.write_text("\n".join(exported["lines"]) + "\n", encoding="utf-8")
    return path


C.export_chat = fake_export

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    export_file = tmp / "chat.txt"
    cfg = dict(C.DEFAULT_CONFIG)
    cfg.update(
        {
            "worker_url": "https://x.workers.dev/",
            "ingest_token": "tok",
            "room_title_keyword": "서충주",
            "chunk_size": 25,
            "export_dir": str(tmp / "exports"),
            "state_file": str(tmp / "state.json"),
            "idle_seconds_before_capture": 0,
            "_export_file": str(export_file),
        }
    )
    state = C.load_state(cfg)

    # 1회차: 60줄 전부
    sent = C.run_once(cfg, state)
    check("1회차 전송 줄 수 60", sent == 60, sent)
    check("1회차 요청 3번(25+25+10)", [len(c["lines"]) for c in calls] == [25, 25, 10], [len(c["lines"]) for c in calls])
    check("요청 URL", calls[0]["url"] == "https://x.workers.dev/ingest", calls[0]["url"])
    check("Bearer 토큰 헤더", calls[0]["headers"]["Authorization"] == "Bearer tok", calls[0]["headers"])
    check("방 이름은 창 제목에서 정리됨", calls[0]["room"] == "서충주 신도시 대화방", calls[0]["room"])

    saved = json.loads((tmp / "state.json").read_text(encoding="utf-8"))
    room = saved["rooms"]["서충주 신도시 대화방"]
    check("상태 키는 방 제목", list(saved["rooms"]) == ["서충주 신도시 대화방"], list(saved["rooms"]))
    check("상태 line_count 60", room["line_count"] == 60, room)
    check("상태 total_sent 60", room["total_sent"] == 60, room)
    check("상태 last_hash 기록", len(room["last_hash"]) == 64, room.get("last_hash"))

    # 2회차: 새 줄 없음 → 요청 0
    calls.clear()
    sent = C.run_once(cfg, state)
    check("2회차 새 줄 없음 → 전송 0·요청 0", sent == 0 and calls == [], (sent, len(calls)))

    # 3회차: 5줄 추가 → 5줄만
    calls.clear()
    exported["lines"] = chat_lines + [f"2026-12-09 11:00:00, 김지훈 : 새 메시지 {i}" for i in range(5)]
    sent = C.run_once(cfg, state)
    check("3회차 새 5줄만 전송", sent == 5 and sum(len(c["lines"]) for c in calls) == 5, (sent, len(calls)))
    check("3회차 첫 요청 내용", calls[0]["lines"][0].endswith("새 메시지 0"), calls[0]["lines"][0])

    # 4회차: 방 이름을 config 로 고정
    calls.clear()
    cfg["room_name"] = "내가정한방"
    exported["lines"] = exported["lines"] + ["추가 1"]
    C.run_once(cfg, state)
    check("room_name 설정 시 그 이름 사용", calls[0]["room"] == "내가정한방", calls[0]["room"])

    # 5회차: 한 번에 보낼 양 제한(max_lines_per_run)
    calls.clear()
    cfg["max_lines_per_run"] = 10
    cfg["room_name"] = ""
    exported["lines"] = exported["lines"] + [f"대량 {i}" for i in range(30)]
    sent = C.run_once(cfg, state)
    check("max_lines_per_run 초과 시 최근 10줄만", sent == 10 and sum(len(c["lines"]) for c in calls) == 10, (sent, [len(c["lines"]) for c in calls]))
    check("최근 줄(꼬리)을 보냄", calls[0]["lines"][-1] == "대량 29", calls[0]["lines"][-1])

    # 6회차: 화면 잠금 → 건너뜀
    calls.clear()
    C.is_session_locked = lambda: True
    sent = C.run_once(cfg, state)
    check("화면 잠금이면 아무것도 안 함", sent is None and calls == [], sent)
    C.is_session_locked = lambda: False

    # 7회차: 창을 못 찾음 → 건너뜀
    calls.clear()
    original_enum = C.enum_windows
    C.enum_windows = lambda: []
    sent = C.run_once(cfg, state)
    check("방 창 없으면 건너뜀", sent is None and calls == [], sent)
    C.enum_windows = original_enum

    # 8회차: 전송 실패 → 상태가 앞으로 나가지 않음
    state2 = C.load_state(cfg)
    state2["rooms"] = {}
    exported["lines"] = ["A", "B", "C"]


    def broken_post(*a, **k):
        raise RuntimeError("네트워크 끊김")

    fake_requests.post = broken_post
    try:
        C.run_once(cfg, state2)
        failed = False
    except RuntimeError:
        failed = True
    after = json.loads((tmp / "state.json").read_text(encoding="utf-8"))
    failed_room = after["rooms"].get("서충주 신도시 대화방", {})
    check("전송 실패 시 예외 발생·수집 지점 안 나감", failed and "line_count" not in failed_room, failed_room)
    check("전송 실패가 상태에 기록됨", "네트워크" in str(failed_room.get("last_error")), failed_room)

ok = sum(1 for _, good, _ in results if good)
for name, good, detail in results:
    print(("[PASS] " if good else "[FAIL] ") + name)
    if not good:
        print("        detail:", detail)
print(f"\n{ok}/{len(results)} 통과")
sys.exit(0 if ok == len(results) else 1)

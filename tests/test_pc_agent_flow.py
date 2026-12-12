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

# ---- 9회차: 창 포커스 보강(v1.1.1) — Alt 키로 잠금 해제, pywinauto 폴백, 잠금 안내
class FakeUser32:
    """_focus_once 가 쓰는 함수만 흥내 내고 호출 순서를 남긴다."""

    def __init__(self, minimized=False, foreground=777, block_foreground=False):
        self.calls = []
        self.minimized = minimized
        self.foreground = foreground
        self.block_foreground = block_foreground
        self.title = "네이버 — Chrome"
        self.class_name = "Chrome_WidgetWin_1"

    def IsWindow(self, hwnd):  # noqa: N802
        return bool(hwnd)

    def IsIconic(self, hwnd):  # noqa: N802
        return bool(self.minimized)

    def ShowWindow(self, hwnd, cmd):  # noqa: N802
        self.calls.append(("ShowWindow", cmd))
        if cmd == C.SW_RESTORE:
            self.minimized = False
        return True

    def GetWindowTextLengthW(self, hwnd):  # noqa: N802
        return len(self.title)

    def GetWindowTextW(self, hwnd, buf, size):  # noqa: N802
        buf.value = self.title
        return len(self.title)

    def GetClassNameW(self, hwnd, buf, size):  # noqa: N802
        buf.value = self.class_name
        return len(self.class_name)

    def GetWindowThreadProcessId(self, hwnd, ptr):  # noqa: N802
        if ptr is not None:
            ptr._obj.value = 4242
        return 100 + int(hwnd or 0) % 50

    def GetForegroundWindow(self):  # noqa: N802
        return self.foreground

    def GetAncestor(self, hwnd, flag):  # noqa: N802
        return hwnd

    def AttachThreadInput(self, a, b, attach):  # noqa: N802
        self.calls.append(("AttachThreadInput", b, bool(attach)))
        return True

    def BringWindowToTop(self, hwnd):  # noqa: N802
        self.calls.append(("BringWindowToTop", hwnd))
        return True

    def SetForegroundWindow(self, hwnd):  # noqa: N802
        self.calls.append(("SetForegroundWindow", hwnd))
        if not self.block_foreground:
            self.foreground = hwnd
            return True
        return False

    def keybd_event(self, vk, scan, flags, extra):  # noqa: N802
        self.calls.append(("keybd_event", vk, flags))
        return None


class FakeKernel32:
    def GetCurrentThreadId(self):  # noqa: N802
        return 7


def with_fake_win32(minimized=False, foreground=777, block_foreground=False):
    """collector 모듈의 Win32·잠금 상태를 가짜로 바꾸고 되돌릴 함수를 준다."""
    saved = {name: getattr(C, name, None) for name in ("IS_WINDOWS", "user32", "kernel32", "is_session_locked", "process_name")}
    had = {name: hasattr(C, name) for name in saved}
    real_sleep = C.time.sleep
    fake = FakeUser32(minimized=minimized, foreground=foreground, block_foreground=block_foreground)
    C.IS_WINDOWS = True
    C.user32 = fake
    C.kernel32 = FakeKernel32()
    C.is_session_locked = lambda: False
    C.process_name = lambda pid: "chrome.exe" if pid == 4242 else ""
    C.time.sleep = lambda *a, **k: None

    def restore():
        C.time.sleep = real_sleep
        for name, value in saved.items():
            if had[name]:
                setattr(C, name, value)
            elif hasattr(C, name):
                delattr(C, name)

    return fake, restore


fake_u, restore = with_fake_win32(minimized=True)
try:
    focused = C._focus_once(1234, settle=0)
    order = [call[0] for call in fake_u.calls]
    alt = [i for i, name in enumerate(order) if name == "keybd_event"]
    check("포커스: 성공 판정", focused is True, fake_u.calls)
    check("포커스: Alt 키 누름·뗌", [fake_u.calls[i][1:] for i in alt] == [(C.VK_MENU, 0), (C.VK_MENU, C.KEYEVENTF_KEYUP)], fake_u.calls)
    check("포커스: Alt 키가 SetForegroundWindow 보다 먼저", alt and max(alt) < order.index("SetForegroundWindow"), fake_u.calls)
    check("포커스: 최소화면 SW_RESTORE", ("ShowWindow", C.SW_RESTORE) in fake_u.calls, fake_u.calls)
    check("포커스: 붙인 스레드는 모두 떼어 냄", [c[1] for c in fake_u.calls if c[0] == "AttachThreadInput" and c[2]] == [c[1] for c in fake_u.calls if c[0] == "AttachThreadInput" and not c[2]] and any(c[0] == "AttachThreadInput" for c in fake_u.calls), fake_u.calls)
    message = C.focus_failure_message(1234)
    check("포커스 안내: 잠금·절전 안내 포함", "PC 화면 잠금이나 절전 상태가 켜져 있으면 해제해 주세요" in message, message)
    check("포커스 안내: 포커스 잡은 창 이름", "네이버 — Chrome" in message, message)
finally:
    restore()

fake_u, restore = with_fake_win32(block_foreground=True)
fallback = {"n": 0}
original_pywinauto = C.pywinauto_set_focus
try:
    def fake_set_focus(hwnd):
        fallback["n"] += 1
        fake_u.foreground = hwnd
        return True

    C.pywinauto_set_focus = fake_set_focus
    check("포커스: 3회 실패 뒤 pywinauto 폴백으로 성공", C.focus_window(1234) is True, fake_u.calls)
    check("포커스: pywinauto 폴백은 1회만", fallback["n"] == 1, fallback)
finally:
    C.pywinauto_set_focus = original_pywinauto
    restore()

# ---- 10회차: 자동 업데이트(v1.2.0) — 검증을 별도 파일(test_pc_agent_update.py)에서 그대로 불러 함께 돌린다
#      (CI 워크플로는 이 파일만 실행하므로, 자동 업데이트 핵심 검증도 여기서 반드시 돌아야 한다)
import importlib.util  # noqa: E402

_update_path = Path(__file__).resolve().parent / "test_pc_agent_update.py"
_spec = importlib.util.spec_from_file_location("test_pc_agent_update", str(_update_path))
_update_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_update_mod)
update_results = _update_mod.run_checks()
results.extend(update_results)
check("자동 업데이트 검증 항목이 함께 돌았음(60개 이상)", len(update_results) >= 60, len(update_results))

# ---- 11회차: 업데이트 확인이 실패해도 수집은 그대로 진행된다(무중단)
sys.modules["requests"] = fake_requests
fake_requests.post = fake_post  # 8회차에서 끊어 둔 전송을 되돌린다
calls.clear()
C.maybe_auto_update = lambda *a, **k: {"status": "error", "kind": "network", "detail": "확인 실패(가짜)"}
try:
    with tempfile.TemporaryDirectory() as tmp3_name:
        tmp3 = Path(tmp3_name)
        cfg3 = dict(cfg)
        cfg3.update(
            {
                "export_dir": str(tmp3 / "exports"),
                "state_file": str(tmp3 / "state.json"),
                "_export_file": str(tmp3 / "chat.txt"),
                "room_name": "",
                "max_lines_per_run": 5000,
            }
        )
        exported["lines"] = ["A", "B", "업데이트 실패 뒤 새 줄"]
        sent = C.run_once(cfg3, {"version": 1, "rooms": {}})
    check("업데이트 확인 실패 뒤에도 수집 계속", sent == 3 and calls and calls[-1]["lines"][-1] == "업데이트 실패 뒤 새 줄", (sent, [c["lines"][-1] for c in calls]))
except Exception as exc:  # noqa: BLE001
    check("업데이트 확인 실패 뒤에도 수집 계속", False, repr(exc))

ok = sum(1 for _, good, _ in results if good)
for name, good, detail in results:
    print(("[PASS] " if good else "[FAIL] ") + name)
    if not good:
        print("        detail:", detail)
print(f"\n{ok}/{len(results)} 통과")
sys.exit(0 if ok == len(results) else 1)
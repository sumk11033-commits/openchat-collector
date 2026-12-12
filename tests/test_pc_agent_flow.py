#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_once 흐름 검증: Windows API·카카오톡·네트워크를 가짜로 바꿔
'새 줄만 골라 나눠 보내고, 상태를 맞게 남기는지' 를 확인한다.
"""
import json
import os
import sys
import tempfile
import time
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

# ---- 9회차: 창 포커스 보강(v1.2.1) — 대상 창(hwnd) 지정·SwitchToThisWindow·Alt 키는 실패했을 때만
class FakeUser32:
    """_focus_once 가 쓰는 함수만 흉내 내고 호출 순서를 남긴다."""

    def __init__(self, minimized=False, foreground=777, block_foreground=False, switch_works=False):
        self.calls = []
        self.minimized = minimized
        self.foreground = foreground
        self.block_foreground = block_foreground  # True 면 SetForegroundWindow 가 무시된다(포커스 잠금)
        self.switch_works = switch_works  # True 면 SwitchToThisWindow 가 창을 올린다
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

    def SwitchToThisWindow(self, hwnd, flag):  # noqa: N802
        self.calls.append(("SwitchToThisWindow", hwnd, bool(flag)))
        if self.switch_works:
            self.foreground = hwnd
        return None

    def keybd_event(self, vk, scan, flags, extra):  # noqa: N802
        self.calls.append(("keybd_event", vk, flags))
        return None


class FakeKernel32:
    def GetCurrentThreadId(self):  # noqa: N802
        return 7


def with_fake_win32(minimized=False, foreground=777, block_foreground=False, switch_works=False):
    """collector 모듈의 Win32·잠금 상태를 가짜로 바꾸고 되돌릴 함수를 준다."""
    saved = {name: getattr(C, name, None) for name in ("IS_WINDOWS", "user32", "kernel32", "is_session_locked", "process_name")}
    had = {name: hasattr(C, name) for name in saved}
    real_sleep = C.time.sleep
    fake = FakeUser32(minimized=minimized, foreground=foreground, block_foreground=block_foreground, switch_works=switch_works)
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


def install_fake_pywinauto(fake_user32):
    """pywinauto.Application 을 가짜로 바꾼다. top_window() 는 부르면 바로 실패한다."""
    created = {"window_handles": [], "connect_handles": [], "top_window_called": 0}

    class FakeControl:
        def __init__(self, handle):
            self.handle = handle

        def set_focus(self):
            fake_user32.foreground = self.handle
            return self

    class FakeApp:
        def __init__(self, backend=None):
            self.backend = backend

        def connect(self, handle=None, **kwargs):
            created["connect_handles"].append(handle)
            return self

        @property
        def top_window(self):
            # v1.2.0 버그: 프로세스의 다른 최상위 창(제목 없는 EVA_Window_Dblclk)을 잡았다.
            created["top_window_called"] += 1
            raise AssertionError("top_window() 는 엉뚱한 최상위 창을 잡는다 — window(handle=hwnd) 를 써야 한다")

        def window(self, handle=None, **kwargs):
            created["window_handles"].append(handle)
            return FakeControl(handle)

    saved = {name: sys.modules.get(name) for name in ("pywinauto", "pywinauto.application")}
    had = {name: name in sys.modules for name in saved}
    sys.modules["pywinauto"] = types.SimpleNamespace(Application=FakeApp)

    def restore():
        for name, value in saved.items():
            if had[name]:
                sys.modules[name] = value
            else:
                sys.modules.pop(name, None)

    return created, restore


# 9-1) 이미 이 창이 포커스를 잡고 있으면 아무 키도 누르지 않고 성공
fake_u, restore = with_fake_win32(foreground=1234)
try:
    focused = C._focus_once(1234, settle=0)
    check("포커스: 이미 잡혀 있으면 키 입력 없이 성공", focused is True and fake_u.calls == [], fake_u.calls)
    check("포커스: 이미 잡혀 있으면 focus_window 도 그대로", C.focus_window(1234) is True and fake_u.calls == [], fake_u.calls)
finally:
    restore()

# 9-2) 1차 SetForegroundWindow 가 되면 Alt 키를 누르지 않는다
fake_u, restore = with_fake_win32(minimized=True)
try:
    focused = C._focus_once(1234, settle=0)
    order = [call[0] for call in fake_u.calls]
    check("포커스: 성공 판정", focused is True, fake_u.calls)
    check("포커스: 1차가 되면 Alt 키를 누르지 않음", "keybd_event" not in order, fake_u.calls)
    check("포커스: 최소화면 SW_RESTORE", ("ShowWindow", C.SW_RESTORE) in fake_u.calls, fake_u.calls)
    check("포커스: BringWindowToTop 뒤 SetForegroundWindow", order.index("BringWindowToTop") < order.index("SetForegroundWindow"), fake_u.calls)
    check(
        "포커스: 붙인 스레드는 모두 떼어 냄",
        [c[1] for c in fake_u.calls if c[0] == "AttachThreadInput" and c[2]] == [c[1] for c in fake_u.calls if c[0] == "AttachThreadInput" and not c[2]]
        and any(c[0] == "AttachThreadInput" for c in fake_u.calls),
        fake_u.calls,
    )
    message = C.focus_failure_message(1234)
    check("포커스 안내: 잠금·절전 안내 포함", "PC 화면 잠금이나 절전 상태가 켜져 있으면 해제해 주세요" in message, message)
    check("포커스 안내: 포커스 잡은 창 이름", "네이버 — Chrome" in message, message)
finally:
    restore()

# 9-3) SetForegroundWindow 가 막히면 SwitchToThisWindow(hwnd, True) 로 창 핸들을 직접 올린다
fake_u, restore = with_fake_win32(block_foreground=True, switch_works=True)
try:
    focused = C._focus_once(1234, settle=0)
    order = [call[0] for call in fake_u.calls]
    check("포커스: SwitchToThisWindow(hwnd, True) 사용", ("SwitchToThisWindow", 1234, True) in fake_u.calls, fake_u.calls)
    check("포커스: SwitchToThisWindow 로 되면 Alt 없이 성공", focused is True and "keybd_event" not in order, fake_u.calls)
finally:
    restore()

# 9-4) 둘 다 실패할 때만 Alt 키 — 두 번(잠금 해제 + 메뉴 모드 되돌리기)
fake_u, restore = with_fake_win32(block_foreground=True)
try:
    focused = C._focus_once(1234, settle=0)
    order = [call[0] for call in fake_u.calls]
    alt = [i for i, name in enumerate(order) if name == "keybd_event"]
    check("포커스: Alt 키는 1차 SetForegroundWindow 실패 뒤에만", focused is False and bool(alt) and min(alt) > order.index("SetForegroundWindow"), fake_u.calls)
    check(
        "포커스: Alt 누름·뗌을 두 번(메뉴 모드가 남지 않게)",
        [fake_u.calls[i][1:] for i in alt] == [(C.VK_MENU, 0), (C.VK_MENU, C.KEYEVENTF_KEYUP), (C.VK_MENU, 0), (C.VK_MENU, C.KEYEVENTF_KEYUP)],
        fake_u.calls,
    )
finally:
    restore()

# 9-5) pywinauto 폴백은 반드시 app.window(handle=hwnd) — 제목 없는 EVA_Window_Dblclk 를 잡지 않는다
fake_u, restore = with_fake_win32(block_foreground=True)
created, undo_pywinauto = install_fake_pywinauto(fake_u)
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

fake_u, restore = with_fake_win32(block_foreground=True)
created, undo_pywinauto = install_fake_pywinauto(fake_u)
try:
    check("포커스: pywinauto 폴백이 app.window(handle=hwnd) 사용", C.pywinauto_set_focus(1234) is True and created["window_handles"] == [1234], created)
    check("포커스: pywinauto 폴백이 connect(handle=hwnd) 사용", created["connect_handles"] == [1234], created)
    check("포커스: pywinauto 폴백이 top_window() 를 쓰지 않음", created["top_window_called"] == 0, created)
    check("포커스: 폴백이 잡은 창은 대상 창(1234)", fake_u.foreground == 1234, fake_u.foreground)
finally:
    undo_pywinauto()
    restore()

fake_u, restore = with_fake_win32(foreground=0x2A3B)
try:
    fake_u.title = ""
    fake_u.class_name = "EVA_Window_Dblclk"
    message = C.focus_failure_message(1234)
    check("포커스 안내: 제목 없는 창은 클래스와 hwnd 표시", "클래스 EVA_Window_Dblclk" in message and f"0x{0x2A3B:x}" in message, message)
finally:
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

# ---- 12회차: 대기 중 1분 확인 · 콘솔 u/restart 로 바로 재시작 (v1.2.2)
#      수집 사이 대기에 들어가면 60초마다 깨어 새 버전을 보고, 새 버전이 있으면 기다리지 않고 끝난다.
#      콘솔에 'u'(또는 restart)를 치면 대기를 바로 끊고 확인해, 최신이면 그 자리에서 다시 수집한다.
_up_fake = _update_mod.FakeHTTP()
sys.modules["requests"] = _up_fake
_saved_last_check = C._last_update_check

check("버전 1.2.4", C.VERSION == "1.2.4", C.VERSION)
_hint_line = f"다음 수집: {C.next_run_text(30)} (약 30분 뒤) — 창을 닫지 마세요. {C.CONSOLE_UPDATE_HINT}"
check("대기 안내 줄에 u/restart 안내 포함", "'u' 또는 'restart'" in _hint_line and "Enter" in _hint_line, _hint_line)

# (1) 30분 대기 중 3분째에 새 버전이 보이면 180초만에 끝난다(30분을 기다리지 않는다)
_slept = []
_ticks = {"n": 0}


def _gate_found_third():
    _ticks["n"] += 1
    return _ticks["n"] >= 3


_outcome = C.wait_for_next_cycle(30 * 60, on_tick=_gate_found_third, sleep_func=_slept.append)
check("30분 대기 중 새 버전: 180초만에 즉시 종료", _outcome["reason"] == "update" and _outcome["waited"] == 180, _outcome)
check("대기는 60초 조각으로만 잔다", _slept == [60.0, 60.0, 60.0], _slept)

# (2) 304(바뀐 것 없음)면 중단 없이 대기를 이어 간다
_slept2 = []
_outcome = C.wait_for_next_cycle(180, on_tick=lambda: False, sleep_func=_slept2.append)
check("304(최신)에는 중단 없이 계속 기다린다", _outcome["reason"] == "timeout" and _outcome["ticks"] == 3 and _slept2 == [60.0, 60.0, 60.0], _outcome)

# (3) 콘솔 'u' → 대기를 끊고 바로 확인 → 최신이면 그 자리에서 다시 수집
try:
    with tempfile.TemporaryDirectory() as t12_name:
        t12 = Path(t12_name)
        exe12 = t12 / "OpenChatCollector.exe"
        exe12.write_bytes(_update_mod.OLD_BYTES)
        _up_fake.calls.clear()
        _up_fake.api = _update_mod.FakeResponse(200, _update_mod.release_payload(_update_mod.OLD_BYTES))

        class TypingStdin:
            """readline 이 한 줄을 주고(콘솔처럼) 그 뒤에는 EOF — 콘솔 입력을 흉내 낸다."""

            def __init__(self, line):
                self.line = line
                self.sent = 0

            def readline(self):
                if self.sent == 0:
                    self.sent += 1
                    return self.line
                return ""

        stdin12 = TypingStdin("u\n")
        watcher12 = C.ConsoleCommandWatcher(stdin12).start()
        _chunks = []

        def _sleep_then_type(chunk):
            _chunks.append(chunk)
            deadline = time.time() + 5
            while time.time() < deadline and not watcher12.has_command():
                time.sleep(0.01)

        with _update_mod.frozen():
            C._last_update_check = 0.0
            _outcome = C.wait_for_next_cycle(30 * 60, on_tick=lambda: False, watcher=watcher12, sleep_func=_sleep_then_type)
            check("콘솔 'u': 30분을 기다리지 않고 바로 끊는다", _outcome["reason"] == "command" and _outcome["waited"] < 60, _outcome)
            check("콘솔 'u': 명령을 꺼내면 큐가 빈다", watcher12.take() == "update" and watcher12.has_command() is False, watcher12.has_command())
            action12 = C.manual_update_check(cfg, work_dir=t12, exe_path=exe12)
        watcher12.close()

        check("콘솔 'u': 최신이면 바로 수집으로 이어진다", action12 == "collect", action12)
        check("콘솔 'u': 간격·ETag 무시하고 한 번 확인", [call for call in _up_fake.api_calls() if "If-None-Match" in call["headers"]] == [], _up_fake.api_calls()[:1])

        # 이어서 실제 수집이 바로 돌아간다(새 줄만 전송) — 전송은 흐름 테스트의 가짜 requests 로
        sys.modules["requests"] = fake_requests
        cfg12 = dict(cfg)
        cfg12.update(
            {
                "export_dir": str(t12 / "exports"),
                "state_file": str(t12 / "state.json"),
                "_export_file": str(t12 / "chat.txt"),
                "room_name": "",
                "max_lines_per_run": 5000,
            }
        )
        state12 = C.load_state(cfg12)
        exported["lines"] = ["2026-12-12 10:00:00, 이웃 : 첫 줄"]
        C.run_once(cfg12, state12)
        exported["lines"] = exported["lines"] + ["2026-12-12 10:02:00, 이웃 : 콘솔 명령 뒤 수집"]
        calls.clear()
        sent12 = C.run_once(cfg12, state12)
        check(
            "콘솔 명령 뒤 바로 수집: 새 줄만 전송",
            sent12 == 1 and calls and calls[-1]["lines"] == ["2026-12-12 10:02:00, 이웃 : 콘솔 명령 뒤 수집"],
            (sent12, [c["lines"] for c in calls]),
        )
except Exception as exc:  # noqa: BLE001
    check("콘솔 'u' 로 바로 재시작 흐름", False, repr(exc))
finally:
    C._last_update_check = _saved_last_check
    sys.modules["requests"] = fake_requests

# ---- 13회차: 한글 사용자 폴더(C:\\Users\\김지훈\\Downloads\\...) 에서 자동 업데이트 교체 (v1.2.3)
#      update_collector.bat 이 폴더 경로를 담지 않고(파일명만), chcp 65001 없이 로캘 인코딩으로 써지는지.
try:
    import subprocess as _sp13

    with tempfile.TemporaryDirectory() as t13_name:
        t13 = Path(t13_name)
        home13 = t13 / "김지훈" / "Downloads"
        home13.mkdir(parents=True, exist_ok=True)
        exe13 = home13 / "OpenChatCollector.exe"
        new13 = home13 / ("OpenChatCollector.exe" + C.UPDATE_NEW_SUFFIX)
        exe13.write_bytes(_update_mod.OLD_BYTES)
        new13.write_bytes(_update_mod.NEW_BYTES)

        script13 = C.build_update_batch(exe13, new13, args=["--once"])
        check(
            "한글 경로: 교체 배치가 폴더 경로 대신 파일명만 쓴다",
            'set "TARGET=OpenChatCollector.exe"' in script13 and str(home13) not in script13 and 'cd /d "%~dp0"' in script13,
            script13.splitlines()[:7],
        )

        _saved_popen13 = _sp13.Popen
        _saved_win13 = C.IS_WINDOWS
        _saved_enc13 = C.batch_file_encoding
        _popen13 = []

        def _fake_popen13(argv, **kwargs):
            _popen13.append((list(argv), dict(kwargs)))
            return object()

        _sp13.Popen = _fake_popen13
        C.IS_WINDOWS = True
        if os.name != "nt":  # Linux 검증 — mbcs 코덱이 없어 여기서만 직접 지정(Windows CI 는 cp949 그대로)
            C.batch_file_encoding = lambda: "utf-8"
        try:
            launched13 = C.start_update_batch(exe13, new13, args=["--once"], work_dir=home13)
            body13 = launched13.read_bytes()
            check(
                "한글 경로: exe 폴더에서 cmd.exe 로 교체 배치를 띄운다",
                bool(_popen13) and _popen13[0][0][:2] == ["cmd.exe", "/c"] and _popen13[0][1].get("cwd") == str(home13),
                _popen13[:1],
            )
            check(
                "한글 경로: 배치 본문에 한글 폴더 경로가 없다",
                b"OpenChatCollector.exe" in body13 and "김지훈".encode("utf-8") not in body13,
                body13[:200],
            )
            # 한글 Windows(cp949)에서는 chcp 없이, 영문 Windows 에서는 UTF-8 + chcp 65001 로 쓴다
            _enc13 = C.batch_file_encoding()
            if C.UPDATE_BATCH_CHCP_UTF8.encode() in body13:
                try:
                    body13.decode("utf-8")
                    _utf8_ok13 = True
                except UnicodeDecodeError:
                    _utf8_ok13 = False
                check("한글 경로: UTF-8 로 썼으면 chcp 65001 과 함께", _utf8_ok13, body13[:80])
            else:
                try:
                    _locale13 = body13.decode(_enc13)
                    _locale_ok13 = "김지훈" not in _locale13
                except (UnicodeDecodeError, LookupError):
                    _locale_ok13 = False
                check("한글 경로: 로캘 인코딩 본문이면 chcp 없이 그 인코딩으로 읽힘", _locale_ok13, (_enc13, body13[:80]))
            check(
                "한글 경로: 어느 쪽이든 @echo off 로 시작하고 cd /d 로 폴더를 고정한다",
                body13.startswith(b"@echo off") and b'cd /d "%~dp0"' in body13,
                body13[:80],
            )
            check("한글 경로: 배치가 같은 폴더면 move /y 로 파일명만 바꾼다", b'move /y "%NEWFILE%" "%TARGET%"' in body13)
        finally:
            _sp13.Popen = _saved_popen13
            C.IS_WINDOWS = _saved_win13
            C.batch_file_encoding = _saved_enc13
except Exception as exc:  # noqa: BLE001
    check("한글 사용자 폴더 자동 업데이트(v1.2.3)", False, repr(exc))

# ---- 14회차: '대화 내보내기' 완료 팝업 자동 닫기 (v1.2.4)
#      검증을 별도 파일(test_pc_agent_popup.py)에서 그대로 불러 함께 돌린다.
_popup_path = Path(__file__).resolve().parent / "test_pc_agent_popup.py"
_spec_popup = importlib.util.spec_from_file_location("test_pc_agent_popup", str(_popup_path))
_popup_mod = importlib.util.module_from_spec(_spec_popup)
_spec_popup.loader.exec_module(_popup_mod)
popup_results = _popup_mod.run_checks()
results.extend(popup_results)
check("완료 팝업 자동 정리 검증도 함께 돌았음(20개 이상)", len(popup_results) >= 20, len(popup_results))

ok = sum(1 for _, good, _ in results if good)
for name, good, detail in results:
    print(("[PASS] " if good else "[FAIL] ") + name)
    if not good:
        print("        detail:", detail)
print(f"\n{ok}/{len(results)} 통과")
sys.exit(0 if ok == len(results) else 1)
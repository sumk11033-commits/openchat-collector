#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v1.2.1 창 포커스 수정 검증 (pytest)

사용자 PC(v1.2.0) 로그에서 6개 방 모두
`카카오톡 창을 앞으로 꺼내지 못했습니다(지금 포커스를 잡고 있는 창: 클래스 EVA_Window_Dblclk [KakaoTalk.exe])`
로 실패하던 문제:

- 이미 대상 창이 포커스를 잡고 있으면 아무 키도 누르지 않고 바로 성공
- pywinauto 폴백은 `app.top_window()`(프로세스의 다른 최상위 창 = 제목 없는 EVA_Window_Dblclk)가 아니라
  반드시 `app.window(handle=hwnd)` 로 대상 방 창을 잡는다
- 대상 창의 스레드에 붙어 BringWindowToTop + SetForegroundWindow (키 입력 없이)
- 안 되면 SwitchToThisWindow(hwnd, True) 로 창 핸들을 직접 올린다
- Alt 키는 1차 SetForegroundWindow 가 안 먹혔을 때만, 메뉴 모드가 남지 않게 두 번 눌러 되돌린다
- 제목이 빈 창은 클래스명과 함께 hwnd(0x...) 를 보여 준다
"""
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pc-agent"))
import collector as C  # noqa: E402


# --------------------------------------------------------------------------------------
# 가짜 Win32
# --------------------------------------------------------------------------------------
class FakeUser32:
    """_focus_once 가 쓰는 user32 함수만 흉내 낸다. 호출 순서를 calls 에 남긴다."""

    def __init__(
        self,
        minimized=False,
        foreground=777,
        block_foreground=False,
        switch_works=False,
        title="네이버 — Chrome",
        process="chrome.exe",
    ):
        self.calls = []
        self.minimized = minimized
        self.foreground = foreground
        self.block_foreground = block_foreground  # True 면 SetForegroundWindow 가 무시된다(포커스 잠금)
        self.switch_works = switch_works  # True 면 SwitchToThisWindow 가 창을 올린다
        self.title = title
        self.process = process
        self.class_name = "Chrome_WidgetWin_1"
        self.pid = 4242
        self.tids = {}  # hwnd → thread id

    # --- 창 상태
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
        tid = self.tids.get(int(hwnd or 0), 100 + int(hwnd or 0) % 50)
        if ptr is not None:
            ptr._obj.value = self.pid
        return tid

    # --- 포커스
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

    # --- 화면 잠금(입력 데스크톱)
    def OpenInputDesktop(self, flags, inherit, access):  # noqa: N802
        self.calls.append(("OpenInputDesktop",))
        return 0

    def CloseDesktop(self, handle):  # noqa: N802
        return True


class FakeKernel32:
    def __init__(self, tid=7):
        self.tid = tid

    def GetCurrentThreadId(self):  # noqa: N802
        return self.tid


@pytest.fixture
def win32(monkeypatch):
    """가짜 Win32 를 collector 모듈에 꽂고, 느린 대기를 없앤다."""
    fake_user32 = FakeUser32()
    monkeypatch.setattr(C, "IS_WINDOWS", True)
    monkeypatch.setattr(C, "user32", fake_user32, raising=False)
    monkeypatch.setattr(C, "kernel32", FakeKernel32(), raising=False)
    monkeypatch.setattr(C, "is_session_locked", lambda: False)
    monkeypatch.setattr(C, "process_name", lambda pid: "chrome.exe" if pid == 4242 else "")
    monkeypatch.setattr(C.time, "sleep", lambda *_args, **_kwargs: None)
    return fake_user32


def names(calls):
    return [call[0] for call in calls]


# --------------------------------------------------------------------------------------
# 가짜 pywinauto — app.window(handle=hwnd) 만 허용한다
# --------------------------------------------------------------------------------------
def install_fake_pywinauto(monkeypatch, fake_user32=None, fail=False):
    """pywinauto.Application 을 가짜로 바꾼다. top_window() 는 부르면 바로 실패한다."""
    created = {"window_handles": [], "connect_handles": [], "top_window_called": 0}

    class FakeControl:
        def __init__(self, handle):
            self.handle = handle

        def set_focus(self):
            if fail:
                raise RuntimeError("set_focus 실패(가짜)")
            if fake_user32 is not None:
                fake_user32.foreground = self.handle
            return self

    class FakeApp:
        def __init__(self, backend=None):
            self.backend = backend
            created["app"] = self

        def connect(self, handle=None, **kwargs):
            created["connect_handles"].append(handle)
            return self

        @property
        def top_window(self):
            # v1.2.0 버그: 프로세스의 다른 최상위 창(제목 없는 EVA_Window_Dblclk)을 잡았다.
            created["top_window_called"] += 1
            raise AssertionError("top_window() 를 쓰면 엉뚱한 최상위 창을 잡는다 — window(handle=hwnd) 를 써야 한다")

        def window(self, handle=None, **kwargs):
            created["window_handles"].append(handle)
            return FakeControl(handle)

    monkeypatch.setitem(sys.modules, "pywinauto", types.SimpleNamespace(Application=FakeApp))
    return created


# --------------------------------------------------------------------------------------
# 버전
# --------------------------------------------------------------------------------------
def test_version_is_1_2_6():
    assert C.VERSION == "1.2.9"


# --------------------------------------------------------------------------------------
# 이미 포커스를 잡고 있는 경우 — 아무 키도 누르지 않는다
# --------------------------------------------------------------------------------------
def test_focus_once_returns_true_without_keys_when_already_foreground(win32):
    win32.foreground = 1234
    assert C._focus_once(1234, settle=0) is True
    assert win32.calls == [], win32.calls  # ShowWindow·Alt·SetForegroundWindow 모두 없음


def test_focus_window_returns_true_when_already_foreground(win32, monkeypatch):
    win32.foreground = 1234

    def boom(hwnd):
        raise AssertionError("이미 포커스를 잡았는데 pywinauto 폴백을 부르면 안 된다")

    monkeypatch.setattr(C, "pywinauto_set_focus", boom)
    assert C.focus_window(1234) is True
    assert win32.calls == [], win32.calls


# --------------------------------------------------------------------------------------
# 1차 SetForegroundWindow 가 되면 Alt 키를 누르지 않는다
# --------------------------------------------------------------------------------------
def test_focus_once_does_not_tap_alt_when_setforeground_works(win32):
    assert C._focus_once(1234, settle=0) is True
    assert "keybd_event" not in names(win32.calls), win32.calls
    assert ("SetForegroundWindow", 1234) in win32.calls, win32.calls


def test_focus_once_order_attach_topthen_setforeground(win32):
    assert C._focus_once(1234, settle=0) is True
    order = names(win32.calls)
    assert order.index("AttachThreadInput") < order.index("BringWindowToTop") < order.index("SetForegroundWindow"), order


def test_focus_once_restores_minimized_window(win32):
    win32.minimized = True
    assert C._focus_once(1234, settle=0) is True
    assert ("ShowWindow", C.SW_RESTORE) in win32.calls, win32.calls
    assert ("ShowWindow", C.SW_SHOW) not in win32.calls, win32.calls


def test_focus_once_shows_normal_window(win32):
    win32.minimized = False
    assert C._focus_once(1234, settle=0) is True
    assert ("ShowWindow", C.SW_SHOW) in win32.calls, win32.calls
    assert ("ShowWindow", C.SW_RESTORE) not in win32.calls, win32.calls


def test_focus_once_detaches_every_attached_thread(win32):
    win32.foreground = 777
    C._focus_once(1234, settle=0)
    attached = [(c[1], c[2]) for c in win32.calls if c[0] == "AttachThreadInput"]
    assert attached, win32.calls
    # 붙인 tid 는 정확히 한 번씩 떼어 낸다
    on = [tid for tid, flag in attached if flag]
    off = [tid for tid, flag in attached if not flag]
    assert sorted(on) == sorted(off), attached
    assert len(on) >= 2, attached  # 포그라운드 창 스레드 + 대상 창 스레드


# --------------------------------------------------------------------------------------
# SwitchToThisWindow — 대상 창 핸들로 직접 올린다
# --------------------------------------------------------------------------------------
def test_focus_once_uses_switch_to_this_window_with_target_handle(win32):
    win32.block_foreground = True
    win32.switch_works = False
    assert C._focus_once(1234, settle=0) is False
    assert ("SwitchToThisWindow", 1234, True) in win32.calls, win32.calls


def test_focus_once_switch_to_this_window_success_without_keys(win32):
    win32.block_foreground = True
    win32.switch_works = True
    assert C._focus_once(1234, settle=0) is True
    assert win32.foreground == 1234
    assert "keybd_event" not in names(win32.calls), win32.calls  # Alt 없이 끝났다


# --------------------------------------------------------------------------------------
# Alt 키는 1차 SetForegroundWindow 가 안 먹혔을 때만 + 메뉴 모드가 남지 않는다
# --------------------------------------------------------------------------------------
def test_focus_once_taps_alt_only_after_first_failure(win32):
    win32.block_foreground = True
    win32.switch_works = False
    assert C._focus_once(1234, settle=0) is False
    order = names(win32.calls)
    alt = [i for i, n in enumerate(order) if n == "keybd_event"]
    assert alt, win32.calls  # 1차가 실패했으니 Alt 를 쓴다
    assert min(alt) > order.index("SetForegroundWindow"), win32.calls  # 첫 시도 뒤에만
    # 누름·뗌을 두 번(포커스 잠금 해제 + 메뉴 모드 되돌리기) — 4번, 짝이 맞는다
    assert len(alt) == 4, win32.calls
    events = [win32.calls[i][1:] for i in alt]
    assert events == [
        (C.VK_MENU, 0),
        (C.VK_MENU, C.KEYEVENTF_KEYUP),
        (C.VK_MENU, 0),
        (C.VK_MENU, C.KEYEVENTF_KEYUP),
    ], events


def test_focus_once_retries_after_alt(win32):
    win32.block_foreground = True
    win32.switch_works = False

    # Alt 를 누른 뒤에만 SetForegroundWindow 가 먹히는 상황(포커스 잠금)
    original = win32.SetForegroundWindow
    state = {"alt_pressed": False}

    def set_foreground(hwnd):
        if state["alt_pressed"]:
            win32.calls.append(("SetForegroundWindow", hwnd))
            win32.foreground = hwnd
            return True
        return original(hwnd)

    def keybd(vk, scan, flags, extra):
        win32.calls.append(("keybd_event", vk, flags))
        if flags == 0:
            state["alt_pressed"] = True
        return None

    win32.SetForegroundWindow = set_foreground
    win32.keybd_event = keybd
    assert C._focus_once(1234, settle=0) is True
    assert win32.foreground == 1234


def test_focus_once_reports_failure_when_locked(win32):
    win32.block_foreground = True
    win32.switch_works = False
    assert C._focus_once(1234, settle=0) is False


def test_focus_once_false_on_non_windows(monkeypatch):
    monkeypatch.setattr(C, "IS_WINDOWS", False)
    assert C._focus_once(1234, settle=0) is False


def test_tap_alt_key_false_on_non_windows(monkeypatch):
    monkeypatch.setattr(C, "IS_WINDOWS", False)
    assert C.tap_alt_key() is False


# --------------------------------------------------------------------------------------
# pywinauto 폴백 — app.window(handle=hwnd) 로 대상 창을 잡는다 (v1.2.0 버그 회귀 검증)
# --------------------------------------------------------------------------------------
def test_pywinauto_set_focus_uses_target_handle(win32, monkeypatch):
    created = install_fake_pywinauto(monkeypatch, win32)
    assert C.pywinauto_set_focus(1234) is True
    assert created["window_handles"] == [1234], created
    assert created["connect_handles"] == [1234], created
    assert created["top_window_called"] == 0, created
    assert win32.foreground == 1234


def test_pywinauto_set_focus_never_calls_top_window(win32, monkeypatch):
    created = install_fake_pywinauto(monkeypatch, win32)
    C.pywinauto_set_focus(4321)
    assert created["top_window_called"] == 0, created


def test_pywinauto_set_focus_false_when_set_focus_fails(win32, monkeypatch):
    install_fake_pywinauto(monkeypatch, win32, fail=True)
    assert C.pywinauto_set_focus(1234) is False


def test_pywinauto_set_focus_false_on_non_windows(monkeypatch):
    monkeypatch.setattr(C, "IS_WINDOWS", False)
    assert C.pywinauto_set_focus(1234) is False


# --------------------------------------------------------------------------------------
# focus_window — 재시도 + pywinauto 폴백 1회
# --------------------------------------------------------------------------------------
def test_focus_window_retries_three_times(win32):
    win32.block_foreground = True
    win32.switch_works = False
    attempts = {"n": 0}
    original = C._focus_once

    def counting(hwnd, settle=0.6):
        attempts["n"] += 1
        return original(hwnd, settle)

    C._focus_once = counting
    try:
        assert C.focus_window(1234) is False
    finally:
        C._focus_once = original
    assert attempts["n"] == 3, attempts


def test_focus_window_pywinauto_fallback_once(win32, monkeypatch):
    win32.block_foreground = True
    win32.switch_works = False
    calls = {"n": 0}

    def fake_focus(hwnd):
        calls["n"] += 1
        win32.foreground = hwnd  # pywinauto 가 잡아 준 것처럼
        return True

    monkeypatch.setattr(C, "pywinauto_set_focus", fake_focus)
    assert C.focus_window(1234) is True
    assert calls["n"] == 1, calls


def test_focus_window_pywinauto_fallback_focuses_target_not_app_top_window(win32, monkeypatch):
    """v1.2.0 실제 실패 재현: EVA_Window_Dblclk(제목 없음)가 아니라 방 창(1234)이 앞으로 와야 한다."""
    win32.block_foreground = True
    win32.switch_works = False
    install_fake_pywinauto(monkeypatch, win32)
    assert C.focus_window(1234) is True
    assert win32.foreground == 1234, win32.foreground


def test_focus_window_not_tried_when_normal_focus_works(win32, monkeypatch):
    def boom(hwnd):
        raise AssertionError("이미 잡혔는데 폴백을 부르면 안 된다")

    monkeypatch.setattr(C, "pywinauto_set_focus", boom)
    assert C.focus_window(1234) is True


def test_focus_window_skips_fallback_when_pywinauto_fails(win32, monkeypatch):
    win32.block_foreground = True
    win32.switch_works = False
    monkeypatch.setattr(C, "pywinauto_set_focus", lambda hwnd: False)
    assert C.focus_window(1234) is False


# --------------------------------------------------------------------------------------
# 안내 문구 — 잠금 / 다른 창 구분, 제목 없는 창은 hwnd 표시
# --------------------------------------------------------------------------------------
def test_failure_message_names_foreground_window(win32):
    win32.foreground = 777
    win32.title = "네이버 — Chrome"
    message = C.focus_failure_message(1234)
    assert "카카오톡 창을 앞으로 꺼내지 못했습니다" in message, message
    assert "네이버 — Chrome" in message, message
    assert "chrome.exe" in message, message
    assert "PC 화면 잠금이나 절전 상태가 켜져 있으면 해제해 주세요" in message, message
    assert "이번 회차는 건너뜁니다" in message, message


def test_failure_message_shows_class_and_handle_when_title_empty(win32):
    """v1.2.0 실패 문구: `클래스 EVA_Window_Dblclk [KakaoTalk.exe]` — 핸들이 없어 어느 창인지 알 수 없었다."""
    win32.foreground = 0x2A3B
    win32.title = ""
    win32.class_name = "EVA_Window_Dblclk"
    message = C.focus_failure_message(1234)
    assert "클래스 EVA_Window_Dblclk" in message, message
    assert f"0x{0x2A3B:x}" in message, message


def test_describe_foreground_window_keeps_title_when_present(win32):
    win32.foreground = 777
    win32.title = "네이버 — Chrome"
    detail = C.describe_foreground_window()
    assert "네이버 — Chrome" in detail, detail
    assert f"0x{777:x}" not in detail, detail  # 제목이 있으면 핸들은 굳이 찍지 않는다


def test_failure_message_mentions_locked_desktop(win32, monkeypatch):
    monkeypatch.setattr(C, "is_session_locked", lambda: True)
    message = C.focus_failure_message(1234)
    assert "화면이 잠겨 있습니다" in message, message
    assert "PC 화면 잠금이나 절전 상태가 켜져 있으면 해제해 주세요" in message, message


def test_failure_message_detects_lockapp(win32, monkeypatch):
    monkeypatch.setattr(C, "window_info", lambda hwnd: C.WinInfo(hwnd=hwnd, title="", class_name="Windows.UI.Core.CoreWindow", pid=9, process="LockApp.exe"))
    message = C.focus_failure_message(1234)
    assert "LockApp" in message, message


def test_failure_message_without_foreground_window(win32):
    win32.foreground = 0
    message = C.focus_failure_message(1234)
    assert "포그라운드 창이 없습니다" in message, message


def test_failure_message_when_window_is_gone(win32, monkeypatch):
    monkeypatch.setattr(win32, "IsWindow", lambda hwnd: False, raising=False)
    message = C.focus_failure_message(1234)
    assert "창이 닫혔거나 찾을 수 없습니다" in message, message


# --------------------------------------------------------------------------------------
# export_chat 이 새 안내 문구로 실패하는지
# --------------------------------------------------------------------------------------
def test_export_chat_raises_guide_message(win32, monkeypatch, tmp_path):
    monkeypatch.setattr(C, "_load_pywinauto", lambda: (object(), lambda *a, **k: None))
    monkeypatch.setattr(C, "focus_window", lambda hwnd, **k: False)
    cfg = dict(C.DEFAULT_CONFIG, export_dir=str(tmp_path / "exports"), state_file=str(tmp_path / "state.json"))
    win = C.WinInfo(hwnd=1234, title="피클 (3)", class_name="EVA_Window_Dblclk", pid=99, process="KakaoTalk.exe")
    with pytest.raises(RuntimeError) as excinfo:
        C.export_chat(cfg, win)
    message = str(excinfo.value)
    assert "PC 화면 잠금이나 절전 상태가 켜져 있으면 해제해 주세요" in message, message
    assert "이번 회차는 건너뜁니다" in message, message


def test_export_chat_does_not_press_ctrl_s_without_focus(win32, monkeypatch, tmp_path):
    sent = []
    monkeypatch.setattr(C, "_load_pywinauto", lambda: (object(), lambda text, **k: sent.append(text)))
    monkeypatch.setattr(C, "focus_window", lambda hwnd, **k: False)
    cfg = dict(C.DEFAULT_CONFIG, export_dir=str(tmp_path / "exports"), state_file=str(tmp_path / "state.json"))
    win = C.WinInfo(hwnd=1234, title="피클 (3)", class_name="EVA_Window_Dblclk", pid=99, process="KakaoTalk.exe")
    with pytest.raises(RuntimeError):
        C.export_chat(cfg, win)
    assert sent == [], sent  # 포커스가 없으면 엉뚱한 창에 Ctrl+S 를 보내지 않는다


# --------------------------------------------------------------------------------------
# run_once 흐름: 6개 방 모두 포커스 실패 → 예외에 안내 포함
# --------------------------------------------------------------------------------------
def test_run_once_all_rooms_fail_reports_guide(win32, monkeypatch, tmp_path):
    windows = [
        C.WinInfo(hwnd=1000 + i, title=f"방{i} (2)", class_name="EVA_Window_Dblclk", pid=99, process="KakaoTalk.exe")
        for i in range(1, 7)
    ]
    monkeypatch.setattr(C, "find_room_windows", lambda value=None, exclude=None: list(windows))
    monkeypatch.setattr(C, "list_kakao_windows", lambda: list(windows))
    monkeypatch.setattr(C, "wait_until_idle", lambda *a, **k: True)
    monkeypatch.setattr(C, "_load_pywinauto", lambda: (object(), lambda *a, **k: None))
    monkeypatch.setattr(C, "focus_window", lambda hwnd, **k: False)
    cfg = dict(
        C.DEFAULT_CONFIG,
        worker_url="https://x.workers.dev/",
        ingest_token="tok",
        room_title_keyword="",
        room_name="",
        export_dir=str(tmp_path / "exports"),
        state_file=str(tmp_path / "state.json"),
        idle_seconds_before_capture=0,
    )
    state = C.load_state(cfg)
    with pytest.raises(RuntimeError) as excinfo:
        C.run_once(cfg, state)
    message = str(excinfo.value)
    assert "모든 방(6개)" in message, message
    assert "PC 화면 잠금이나 절전 상태가 켜져 있으면 해제해 주세요" in message, message

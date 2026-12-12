#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v1.1.1 창 포커스 보강 검증 (pytest)

30분 대기 뒤 수집할 때 `카카오톡 창을 앞으로 꺼내지 못했습니다` 로 모든 방이 실패하던 문제:

- 최소화면 SW_RESTORE, 아니면 SW_SHOW
- SetForegroundWindow 전에 Alt 키를 눌렀다 떼 포커스 잠금(ForegroundLockTimeout) 해제
- AttachThreadInput 으로 붙인 스레드는 반드시 떼어 낸다
- 스레드 붙이기·BringWindowToTop·SetForegroundWindow 순서
- 3회 실패하면 pywinauto set_focus 폴백을 1회만
- 잠금(LockApp·입력 데스크톱)·다른 창이 포커스를 쥔 경우를 구분한 안내 문구
"""
import sys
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

    def __init__(self, minimized=False, foreground=777, block_foreground=False, title="네이버 — Chrome", process="chrome.exe"):
        self.calls = []
        self.minimized = minimized
        self.foreground = foreground
        self.block_foreground = block_foreground  # True 면 SetForegroundWindow 가 무시된다(포커스 잠금)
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
# _focus_once
# --------------------------------------------------------------------------------------
def test_version_is_1_2_0():
    assert C.VERSION == "1.2.0"


def test_focus_once_taps_alt_before_foreground(win32):
    assert C._focus_once(1234, settle=0) is True
    order = names(win32.calls)
    alt = [i for i, n in enumerate(order) if n == "keybd_event"]
    setfg = order.index("SetForegroundWindow")
    assert len(alt) == 2, win32.calls  # 누름 + 뗌
    assert max(alt) < setfg, win32.calls
    assert win32.calls[alt[0]] == ("keybd_event", C.VK_MENU, 0)  # Alt 누름
    assert win32.calls[alt[1]] == ("keybd_event", C.VK_MENU, C.KEYEVENTF_KEYUP)  # Alt 뗌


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


def test_focus_once_reports_failure_when_locked(win32):
    win32.block_foreground = True
    assert C._focus_once(1234, settle=0) is False


def test_focus_once_false_on_non_windows(monkeypatch):
    monkeypatch.setattr(C, "IS_WINDOWS", False)
    assert C._focus_once(1234, settle=0) is False


def test_tap_alt_key_false_on_non_windows(monkeypatch):
    monkeypatch.setattr(C, "IS_WINDOWS", False)
    assert C.tap_alt_key() is False


# --------------------------------------------------------------------------------------
# focus_window — 재시도 + pywinauto 폴백 1회
# --------------------------------------------------------------------------------------
def test_focus_window_retries_three_times(win32):
    win32.block_foreground = True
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
    calls = {"n": 0}

    def fake_focus(hwnd):
        calls["n"] += 1
        win32.foreground = hwnd  # pywinauto 가 잡아 준 것처럼
        return True

    monkeypatch.setattr(C, "pywinauto_set_focus", fake_focus)
    assert C.focus_window(1234) is True
    assert calls["n"] == 1, calls


def test_focus_window_not_tried_when_normal_focus_works(win32, monkeypatch):
    def boom(hwnd):
        raise AssertionError("이미 잡혔는데 폴백을 부르면 안 된다")

    monkeypatch.setattr(C, "pywinauto_set_focus", boom)
    assert C.focus_window(1234) is True


def test_focus_window_skips_fallback_when_pywinauto_fails(win32, monkeypatch):
    win32.block_foreground = True
    monkeypatch.setattr(C, "pywinauto_set_focus", lambda hwnd: False)
    assert C.focus_window(1234) is False


# --------------------------------------------------------------------------------------
# 안내 문구 — 잠금 / 다른 창 구분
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
    monkeypatch.setattr(C, "find_room_windows", lambda value=None: list(windows))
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

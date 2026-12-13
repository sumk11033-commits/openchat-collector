#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
'대화 내보내기' 완료 팝업 자동 닫기 (v1.2.4) 검증
=================================================
사용자 PC 화면에서 카카오톡이 대화를 저장한 뒤 띄우는

    대화 내보내기   [100%]  완료되었습니다.  [폴더열기] [확인]

팝업이 닫히지 않고 남아, 그 뒤 모든 방(``EVA_Window_Dblclk``)의 ``focus_window()`` 가
실패하던 문제를 고친다. 여기서 확인하는 것:

  · 팝업 알아보기 — 제목이 '대화 내보내기'/'내보내기' 이거나, 제목이 없거나 '알림' 이어도
    `확인` 버튼과 '완료되었습니다' 글이 있으면 그 팝업이다. 제목 없는 EVA_Window_Dblclk 도 찾는다.
  · 절대 건드리지 않기 — 채팅방 창(글자 입력칸이 있는 창)·카카오톡 메인 창·
    '대화 내용 저장' 대화상자·덮어쓰기 확인창·취소할 수 있는 창(진행 중인 내보내기)은 고르지 않는다.
  · 닫기 순서 — [확인] 버튼(BM_CLICK) → WM_CLOSE → Enter 메시지 → 포커스가 확인된 Enter → Esc.
    포커스를 못 잡았으면 키를 보내지 않는다(다른 창에 키가 새지 않게).
  · 무중단 — 못 닫아도 예외 없이 0 을 돌려주고 수집은 계속한다.
  · 붙이는 자리 — 수집 회차 시작, 방 창 포커스 직전·실패 뒤, 저장이 끝난 직후에 정리한다.
  · 개인 방 제외 — config.json 의 exclude_room_keywords(예: "김지훈")로 '나와의 채팅'을 뺄 수 있다.
  · 덮어쓰기 확인 창 — 저장 전에 예전 .txt 를 .prev 로 치우고(성공하면 삭제·실패하면 복구),
    그래도 뜨면 '예(Y)' 를 자동으로 누른다. 다른 프로그램의 확인 창은 누르지 않는다 (v1.2.6).

`python -m pytest tests -q` 로 돌고, `tests/test_pc_agent_flow.py` 가 run_checks() 를
불러 Windows CI 에서도 함께 검증한다.

v1.2.9 추가 검증 — 자식 글자가 없는 카카오톡 자체 팝업(EVA_Window_Dblclk)
-----------------------------------------------------------------------
`[폴더열기 | 확인]` 완료 팝업이 화면에 보이는데도 닫히지 않던 문제. 카카오톡이 팝업을
창 안에 직접 그려서 자식 컨트롤 글자가 비어 있으면 아래 기준으로 판단·닫기:

  · 제목 없는 EVA_Window_Dblclk 이 **포커스를 쥐고 있으면** 팝업 (`popup`)
  · 또는 자무 글자 없는 **작은 창**(너비 520·높이 360 이하)
  · 채팅방(입력칸 있음·열려 있는 방 창)·메인 창·숨긴 창·0x0 보조창은 절대 닫지 않는다
  · WM_CLOSE 가 안 통하면 오른쪽 아래 [확인] 자리 좌표를 창 메시지로 눌러 본다(커서 안 움직임)
  · 포커스가 실패할 때마다 포커스를 쥔 카카오톡 팝업이면 그 창을 닫고 다시 시도한다
"""
from __future__ import annotations

import copy
import ctypes
import importlib
import sys
import tempfile
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "pc-agent") not in sys.path:
    sys.path.insert(0, str(ROOT / "pc-agent"))
import collector as C  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

_MISSING = object()


# --------------------------------------------------------------------------------------
# 가짜 카카오톡 화면
# --------------------------------------------------------------------------------------
class FakeChild:
    """팝업 안의 버튼·글자 컨트롤."""

    def __init__(self, hwnd: int, class_name: str = "Button", text: str = ""):
        self.hwnd = hwnd
        self.class_name = class_name
        self.text = text


class FakeWindow:
    def __init__(
        self,
        hwnd: int,
        title: str = "",
        children=(),
        class_name: str = "EVA_Window_Dblclk",
        process: str = "KakaoTalk.exe",
        pid: int = 99,
        visible: bool = True,
        size=(400, 180),
    ):
        self.hwnd = hwnd
        self.title = title
        self.children = list(children)
        self.class_name = class_name
        self.process = process
        self.pid = pid
        self.visible = visible
        self.size = size  # GetWindowRect/GetClientRect 가 돌려줄 (너비, 높이)
        self.alive = True

    def as_wininfo(self) -> "C.WinInfo":
        return C.WinInfo(
            hwnd=self.hwnd,
            title=self.title,
            class_name=self.class_name,
            pid=self.pid,
            process=self.process,
        )

    def controls(self) -> list:
        return [(child.class_name, child.text, child.hwnd) for child in self.children]


class FakeUser32:
    """팝업 찾기·닫기에 쓰는 user32 함수만 흉내 낸다. 무슨 창에 무슨 메시지를 보냈는지 남긴다."""

    def __init__(
        self,
        windows,
        foreground=0,
        accept_foreground=True,
        obey_close=True,
        obey_click=True,
        obey_click_area=True,
    ):
        self.windows = {win.hwnd: win for win in windows}
        # 자식 컨트롤(버튼)도 글자·클래스로 읽을 수 있게 따로 모아 둔다
        self.children = {child.hwnd: child for win in windows for child in win.children}
        self.foreground = foreground
        self.accept_foreground = accept_foreground
        self.obey_close = obey_close  # False 면 WM_CLOSE/Enter 메시지를 무시하는 고집 센 팝업
        self.obey_click = obey_click  # False 면 [확인] 클릭(+BM_CLICK)을 무시한다
        self.obey_click_area = obey_click_area  # False 면 [확인] 자리 좌표 클릭을 무시한다
        self.sent = []  # SendMessageW
        self.posted = []  # PostMessageW
        self.keys = []  # 전역 키 입력(send_keys)

    # --- 창 읽기
    def IsWindow(self, hwnd):  # noqa: N802
        win = self.windows.get(int(hwnd or 0))
        if win:
            return bool(win.alive)
        return int(hwnd or 0) in self.children

    def IsWindowVisible(self, hwnd):  # noqa: N802
        win = self.windows.get(int(hwnd or 0))
        if win:
            return bool(win.alive and win.visible)
        return int(hwnd or 0) in self.children

    def IsIconic(self, hwnd):  # noqa: N802
        return False

    def GetWindowTextLengthW(self, hwnd):  # noqa: N802
        return len(self._text_of(hwnd))

    def GetWindowTextW(self, hwnd, buf, size):  # noqa: N802
        text = self._text_of(hwnd)
        buf.value = text
        return len(text)

    def GetClassNameW(self, hwnd, buf, size):  # noqa: N802
        hwnd = int(hwnd or 0)
        win = self.windows.get(hwnd)
        child = self.children.get(hwnd)
        text = win.class_name if win else (child.class_name if child else "")
        buf.value = text
        return len(text)

    def _text_of(self, hwnd):
        hwnd = int(hwnd or 0)
        win = self.windows.get(hwnd)
        if win:
            return win.title
        child = self.children.get(hwnd)
        return child.text if child else ""

    def GetWindowThreadProcessId(self, hwnd, ptr):  # noqa: N802
        win = self.windows.get(int(hwnd or 0))
        if ptr is not None:
            ptr._obj.value = win.pid if win else 0
        return 11

    def _fill_rect(self, hwnd, ptr):  # noqa: N802
        win = self.windows.get(int(hwnd or 0))
        if win is None:
            return False
        left, top = 10, 10
        width, height = int(win.size[0]), int(win.size[1])
        ptr._obj.left = left
        ptr._obj.top = top
        ptr._obj.right = left + width
        ptr._obj.bottom = top + height
        return True

    def GetWindowRect(self, hwnd, ptr):  # noqa: N802
        return self._fill_rect(hwnd, ptr)

    def GetClientRect(self, hwnd, ptr):  # noqa: N802
        return self._fill_rect(hwnd, ptr)

    def EnumWindows(self, callback, lparam):  # noqa: N802
        for hwnd in list(self.windows):
            if callback(hwnd, lparam) is False:
                break
        return True

    def EnumChildWindows(self, hwnd, callback, lparam):  # noqa: N802
        owner = self.windows.get(int(hwnd or 0))
        for child in (owner.children if owner else []):
            if callback(child.hwnd, lparam) is False:
                break
        return True

    # --- 포커스
    def GetForegroundWindow(self):  # noqa: N802
        return self.foreground

    def GetAncestor(self, hwnd, flag):  # noqa: N802
        return hwnd

    def SetForegroundWindow(self, hwnd):  # noqa: N802
        if self.accept_foreground:
            self.foreground = hwnd
            return True
        return False

    def BringWindowToTop(self, hwnd):  # noqa: N802
        return True

    def ShowWindow(self, hwnd, cmd):  # noqa: N802
        return True

    def SwitchToThisWindow(self, hwnd, flag):  # noqa: N802
        return None

    def AttachThreadInput(self, a, b, attach):  # noqa: N802
        return True

    def keybd_event(self, vk, scan, flags, extra):  # noqa: N802
        return None

    # --- 메시지
    def _owner_of_child(self, child_hwnd):
        for win in self.windows.values():
            if any(child.hwnd == child_hwnd for child in win.children):
                return win
        return None

    def SendMessageW(self, hwnd, msg, wparam, lparam):  # noqa: N802
        self.sent.append((int(hwnd or 0), msg))
        if msg == C.BM_CLICK and self.obey_click:
            owner = self._owner_of_child(int(hwnd or 0))
            if owner:
                owner.alive = False
        return 0

    def PostMessageW(self, hwnd, msg, wparam, lparam):  # noqa: N802
        self.posted.append((int(hwnd or 0), msg))
        win = self.windows.get(int(hwnd or 0))
        if win and self.obey_close:
            if msg == C.WM_CLOSE:
                win.alive = False
            elif msg == C.WM_KEYDOWN and wparam == C.VK_RETURN:
                win.alive = False
        # v1.2.9: 자식 글자가 없는 팝업은 오른쪽 아래 [확인] 자리 클릭으로 닫힌다
        if win and self.obey_click_area and msg == C.WM_LBUTTONDOWN:
            win.alive = False
        return True

    def GetDlgItem(self, hwnd, item):  # noqa: N802
        return 0

    def OpenInputDesktop(self, flags, inherit, access):  # noqa: N802
        return 1

    def CloseDesktop(self, handle):  # noqa: N802
        return True


class FakeKernel32:
    def GetCurrentThreadId(self):  # noqa: N802
        return 1


@contextmanager
def patched(**values):
    """collector 모듈의 이름을 잠깐 바꿔 끼우고 끝나면 되돌린다(다른 테스트 파일이 바꿔 둔 값도 보존)."""
    saved = {}
    for name, value in values.items():
        saved[name] = getattr(C, name, _MISSING)
        setattr(C, name, value)
    try:
        yield
    finally:
        for name, old in saved.items():
            if old is _MISSING:
                try:
                    delattr(C, name)
                except AttributeError:
                    pass
            else:
                setattr(C, name, old)


def kakao_world(windows, **kwargs):
    """가짜 user32·kernel32 를 collector 에 꽂는 준비(process_name 도 가짜 창의 값을 쓴다)."""
    user32 = FakeUser32(windows, **kwargs)
    return user32


@contextmanager
def fake_windows(windows, **kwargs):
    user32 = kakao_world(windows, **kwargs)
    by_pid = {win.pid: win.process for win in windows}
    with patched(
        IS_WINDOWS=True,
        user32=user32,
        kernel32=FakeKernel32(),
        wintypes=wintypes,  # Windows 가 아닌 곳에서도 enum_windows 가 돌게
        WNDENUMPROC=lambda callback: callback,  # Windows 에서는 ctypes 콜백 래퍼
        CHILDENUMPROC=lambda callback: callback,
        process_name=lambda pid: by_pid.get(int(pid or 0), "KakaoTalk.exe"),
        _load_pywinauto=lambda: (None, None),
    ):
        yield user32


def popup_window(hwnd=500, title="대화 내보내기", done=True):
    children = [FakeChild(hwnd + 1, "Button", "폴더열기")]
    if done:
        children.append(FakeChild(hwnd + 2, "Static", "100% 완료되었습니다."))
    children.append(FakeChild(hwnd + 3, "Button", "확인"))
    return FakeWindow(hwnd, title, children)


def room_window(hwnd=1234, title="서충주 신도시 대화방 (2)"):
    return FakeWindow(
        hwnd,
        title,
        [FakeChild(hwnd + 1, "RichEdit20W", ""), FakeChild(hwnd + 2, "Button", "전송")],
    )


# --------------------------------------------------------------------------------------
# 1) 팝업 알아보기
# --------------------------------------------------------------------------------------
def test_detects_export_popup_by_title():
    popup = popup_window()
    assert C.looks_like_export_popup(popup.as_wininfo(), popup.controls()) == "export"
    assert C.find_confirm_button(popup.controls()) == popup.hwnd + 3


def test_detects_titleless_popup_with_confirm_button():
    popup = FakeWindow(
        600,
        "",
        [FakeChild(601, "Button", "확인"), FakeChild(602, "Static", "완료되었습니다.")],
    )
    assert C.looks_like_export_popup(popup.as_wininfo(), popup.controls()) in ("export", "alert")


def test_detects_popup_with_room_name_suffix():
    popup = popup_window(700, "대화 내보내기 - AI로 돈 버는 사람들")
    assert C.looks_like_export_popup(popup.as_wininfo(), popup.controls()) == "export"


def test_never_detects_chat_rooms_or_main_window():
    room = room_window()
    assert C.looks_like_export_popup(room.as_wininfo(), room.controls()) == ""
    # 방 이름에 '내보내기' 가 들어 있어도 글자 입력칸이 있으면 채팅방 창이다
    odd = FakeWindow(1300, "내보내기 스터디", [FakeChild(1301, "Edit", ""), FakeChild(1302, "Button", "전송")])
    assert C.looks_like_export_popup(odd.as_wininfo(), odd.controls()) == ""
    main = FakeWindow(1400, "카카오톡", [])
    assert C.looks_like_export_popup(main.as_wininfo(), main.controls()) == ""
    # 카카오톡이 아닌 프로그램의 같은 제목 창
    chrome = FakeWindow(1500, "대화 내보내기", [], class_name="Chrome_WidgetWin_1", process="chrome.exe", pid=4242)
    assert C.looks_like_export_popup(chrome.as_wininfo(), chrome.controls()) == ""


def test_never_detects_save_dialog_or_overwrite_confirm():
    save = FakeWindow(
        800,
        "대화 내용 저장",
        [FakeChild(801, "Edit", ""), FakeChild(802, "Button", "저장(&S)"), FakeChild(803, "Button", "취소")],
        class_name="#32770",
    )
    assert C.looks_like_export_popup(save.as_wininfo(), save.controls()) == ""
    overwrite = FakeWindow(
        900,
        "카카오톡",
        [
            FakeChild(901, "Static", "이미 같은 이름의 파일이 있습니다. 덮어쓰시겠습니까?"),
            FakeChild(902, "Button", "예(&Y)"),
            FakeChild(903, "Button", "아니오(&N)"),
        ],
        class_name="#32770",
    )
    assert C.looks_like_export_popup(overwrite.as_wininfo(), overwrite.controls()) == ""


def test_never_detects_export_in_progress_with_cancel():
    progress = FakeWindow(1000, "대화 내보내기", [FakeChild(1001, "Button", "취소")])
    assert C.looks_like_export_popup(progress.as_wininfo(), progress.controls()) == ""


def test_find_export_popups_scans_untitled_kakao_windows():
    popup = popup_window(500)
    untitled = FakeWindow(1100, "", [FakeChild(1101, "Static", "완료되었습니다."), FakeChild(1102, "Button", "확인")])
    room = room_window()
    chrome = FakeWindow(1500, "대화 내보내기", [], class_name="Chrome_WidgetWin_1", process="chrome.exe", pid=4242)
    with fake_windows([popup, untitled, room, chrome]):
        found = C.find_export_popups()
    assert sorted(item.hwnd for item in found) == [500, 1100], [item.hwnd for item in found]


# --------------------------------------------------------------------------------------
# 2) 닫기
# --------------------------------------------------------------------------------------
def test_close_clicks_confirm_button_first():
    popup = popup_window(500)
    room = room_window()
    with fake_windows([popup, room]) as user32:
        method = C.close_kakao_popup(C.KakaoPopup(win=popup.as_wininfo(), controls=tuple(popup.controls())), timeout=0.1)
    assert method == "확인 버튼", method
    assert popup.alive is False
    assert user32.sent == [(503, C.BM_CLICK)], user32.sent
    assert user32.posted == [] and user32.keys == []
    assert room.alive is True


def test_close_falls_back_to_wm_close():
    # 버튼을 못 읽는(직접 그린) 팝업 — WM_CLOSE 로 그 창만 닫는다
    popup = FakeWindow(520, "대화 내보내기", [])
    with fake_windows([popup]) as user32:
        method = C.close_kakao_popup(C.KakaoPopup(win=popup.as_wininfo()), timeout=0.1)
    assert method == "WM_CLOSE", method
    assert popup.alive is False
    assert user32.posted == [(520, C.WM_CLOSE)], user32.posted


def test_no_global_keys_when_focus_is_not_ours():
    # 포커스를 못 잡으면 Enter/Esc 를 보내지 않는다(다른 창에 키가 새면 안 된다)
    popup = popup_window(540)
    with fake_windows([popup], accept_foreground=False, obey_close=False, obey_click=False) as user32:
        method = C.close_kakao_popup(C.KakaoPopup(win=popup.as_wininfo(), controls=tuple(popup.controls())), timeout=0.02)
    assert method == "", method
    assert user32.keys == [], user32.keys
    assert popup.alive is True


def test_close_returns_empty_when_everything_fails():
    popup = popup_window(560)
    with fake_windows([popup], obey_close=False, obey_click=False, accept_foreground=False):
        assert C.close_kakao_popup(C.KakaoPopup(win=popup.as_wininfo(), controls=tuple(popup.controls())), timeout=0.02) == ""


# --------------------------------------------------------------------------------------
# 3) 정리(dismiss) — 무중단·재시도
# --------------------------------------------------------------------------------------
def test_dismiss_never_touches_chat_room_windows():
    popup = popup_window(500)
    room = room_window()
    untitled = FakeWindow(1100, "", [FakeChild(1101, "Static", "완료되었습니다."), FakeChild(1102, "Button", "확인")])
    with fake_windows([popup, untitled, room]) as user32:
        closed = C.dismiss_kakao_export_popups()
    assert closed == 2, closed
    assert popup.alive is False and untitled.alive is False
    assert room.alive is True
    touched = {hwnd for hwnd, _msg in user32.sent + user32.posted}
    assert not touched & {1234, 1235, 1236}, touched  # 방 창과 그 버튼에는 아무 메시지도 보내지 않는다


def test_dismiss_retries_when_popup_stays():
    popup = popup_window(500)
    calls = {"find": 0, "close": 0}

    def finder():
        calls["find"] += 1
        return [C.KakaoPopup(win=popup.as_wininfo(), controls=tuple(popup.controls()))] if calls["find"] <= 2 else []

    def closer(_popup):
        calls["close"] += 1
        return "확인 버튼" if calls["close"] >= 2 else ""

    with patched(IS_WINDOWS=True):
        closed = C.dismiss_kakao_export_popups(attempts=2, finder=finder, closer=closer)
    assert closed == 1, closed
    assert calls["find"] == 2 and calls["close"] == 2, calls


def test_dismiss_survives_errors():
    def boom():
        raise RuntimeError("창 목록을 읽다 실패")

    with patched(IS_WINDOWS=True):
        assert C.dismiss_kakao_export_popups(finder=boom) == 0
    with patched(IS_WINDOWS=False):
        assert C.dismiss_kakao_export_popups() == 0


def test_dismiss_without_popups_costs_nothing():
    room = room_window()
    with fake_windows([room]) as user32:
        assert C.dismiss_kakao_export_popups() == 0
    assert user32.sent == [] and user32.posted == [] and user32.keys == []


# --------------------------------------------------------------------------------------
# 3-b) 자식 글자가 없는 카카오톡 자체 팝업 (v1.2.9)
# --------------------------------------------------------------------------------------
def custom_popup(hwnd=1250, title="", size=(320, 150), **kwargs):
    """카카오톡이 직접 그린 팝업 — 자식 컨트롤(버튼 글자)이 하나도 없다."""
    return FakeWindow(hwnd, title, [], size=size, **kwargs)


def test_detects_custom_popup_holding_foreground_without_child_text():
    popup = custom_popup(1250)
    with fake_windows([popup], foreground=popup.hwnd):
        kind = C.looks_like_export_popup(popup.as_wininfo(), popup.controls())
    assert kind == "popup", kind


def test_detects_small_dialog_without_child_text_even_if_not_foreground():
    popup = custom_popup(1260, "알림", size=(300, 140))
    with fake_windows([popup], foreground=0):
        assert C.looks_like_export_popup(popup.as_wininfo(), popup.controls()) == "popup"


def test_custom_popup_never_matches_chat_rooms_main_or_hidden_windows():
    room = room_window()  # 글자 입력칸이 있는 채팅방
    no_input_room = FakeWindow(1300, "피클 오픈채팅 (3)", [], size=(300, 140))  # 입력칸을 못 읽은 방
    main = FakeWindow(1400, "카카오톡", [], size=(900, 700))
    hidden = FakeWindow(1500, "", [], visible=False, size=(320, 150))
    tiny = FakeWindow(1600, "", [], size=(0, 0))
    windows = [room, no_input_room, main, hidden, tiny]
    with fake_windows(windows, foreground=main.hwnd):
        kinds = [C.looks_like_export_popup(w.as_wininfo(), w.controls()) for w in windows]
    assert kinds == ["", "", "", "", ""], kinds


def test_custom_popup_never_matches_big_untitled_window_without_focus():
    big = FakeWindow(1700, "", [], size=(900, 700))
    with fake_windows([big], foreground=0):
        assert C.looks_like_export_popup(big.as_wininfo(), big.controls()) == ""


def test_close_custom_popup_uses_wm_close():
    popup = custom_popup(1270)
    with fake_windows([popup]):
        method = C.close_kakao_popup(C.KakaoPopup(win=popup.as_wininfo(), kind="popup"), timeout=0.1)
    assert method == "WM_CLOSE", method
    assert popup.alive is False


def test_close_custom_popup_clicks_confirm_area_when_wm_close_ignored():
    popup = custom_popup(1280)
    with fake_windows([popup], obey_close=False) as user32:
        method = C.close_kakao_popup(C.KakaoPopup(win=popup.as_wininfo(), kind="popup"), timeout=0.1)
    assert method == "확인 영역 클릭", method
    assert popup.alive is False
    assert any(msg == C.WM_LBUTTONDOWN for _hwnd, msg in user32.posted), user32.posted
    assert user32.keys == [], user32.keys  # 커서·글로벌 키는 쓰지 않는다


def test_dismiss_closes_foreground_custom_popup_and_keeps_room():
    popup = custom_popup(1290)
    room = room_window()
    with fake_windows([popup, room], foreground=popup.hwnd) as user32:
        closed = C.dismiss_kakao_export_popups()
    assert closed == 1, closed
    assert popup.alive is False and room.alive is True
    touched = {hwnd for hwnd, _msg in user32.sent + user32.posted}
    assert not touched & {room.hwnd, room.hwnd + 1, room.hwnd + 2}, touched


def test_close_foreground_kakao_popup_leaves_chat_room_alone():
    room = room_window(1234)
    with fake_windows([room], foreground=room.hwnd) as user32:
        assert C.close_foreground_kakao_popup() == ""
    assert room.alive is True
    assert user32.sent == [] and user32.posted == []


def test_focus_window_closes_foreground_custom_popup_and_retries():
    """포커스 실패의 원인이 자체 팝업이면 그 창을 닫고 다시 시도해 결국 포커스를 잡는다."""
    room = room_window(1234)
    popup = custom_popup(1300)
    events = []

    def fake_dismiss(*args, **kwargs):
        events.append("dismiss")
        return 0  # 팝업 찾기가 이 창을 놓쳤어도 안전망이 닫는다

    def make_focus_once(user32):
        def fake_focus_once(hwnd, settle=0.6):
            events.append("focus_once")
            if popup.alive:
                return False  # 팝업이 포커스를 쥐고 있으면 안 된다
            user32.foreground = hwnd
            return True

        return fake_focus_once

    with fake_windows([room, popup], foreground=popup.hwnd) as user32:
        with patched(dismiss_kakao_export_popups=fake_dismiss, _focus_once=make_focus_once(user32)):
            assert C.focus_window(room.hwnd) is True
        assert popup.alive is False
        assert room.alive is True
        assert events == ["dismiss", "focus_once", "dismiss", "focus_once"], events


# --------------------------------------------------------------------------------------
# 4) 붙이는 자리 — 회차 시작 · 포커스 직전/실패 뒤 · 저장 직후
# --------------------------------------------------------------------------------------
def test_run_once_dismisses_popups_before_rooms():
    events = []
    room = room_window()

    def fake_find_room_windows(keyword=None, exclude=None):
        events.append(("find_rooms", keyword, exclude))
        return [room]

    with patched(
        IS_WINDOWS=True,
        is_session_locked=lambda: False,
        dismiss_kakao_export_popups=lambda *a, **k: (events.append(("dismiss",)), 1)[1],
        find_room_windows=fake_find_room_windows,
        collect_room=lambda cfg, state, win, multi=False: (events.append(("collect", win.title)), 0)[1],
        match_room_windows=lambda windows, keyword, exclude="": [],
        enum_windows=lambda: [room.as_wininfo()],
    ):
        sent = C.run_once({"room_title_keyword": "*", "exclude_room_keywords": "김지훈"}, {"version": 1, "rooms": {}})

    assert sent == 0
    assert events[0] == ("dismiss",), events
    assert events[1][0] == "find_rooms" and events[1][2] == "김지훈", events
    assert ("collect", room.title) in events, events


def test_focus_window_dismisses_popup_before_giving_up():
    room = room_window()
    popup = popup_window(500)
    events = []

    def fake_dismiss(*args, **kwargs):
        events.append("dismiss")
        popup.alive = False
        user32.foreground = 0  # 팝업이 닫히면 포커스는 비어 있다
        return 1

    def fake_focus_once(hwnd, settle=0.6):
        events.append("focus_once")
        user32.foreground = hwnd
        return True

    user32 = FakeUser32([room, popup], foreground=popup.hwnd)
    with patched(
        IS_WINDOWS=True,
        user32=user32,
        kernel32=FakeKernel32(),
        dismiss_kakao_export_popups=fake_dismiss,
        _focus_once=fake_focus_once,
        _load_pywinauto=lambda: (None, None),
        time=type("T", (), {"sleep": staticmethod(lambda *_: None), "time": staticmethod(lambda: 0.0)}),
    ):
        assert C.focus_window(room.hwnd) is True
    assert events == ["dismiss", "focus_once"], events


def test_focus_window_succeeds_when_popup_dismissal_brings_room_forward():
    room = room_window()
    popup = popup_window(500)
    user32 = FakeUser32([room, popup], foreground=popup.hwnd)
    events = []

    def fake_dismiss(*args, **kwargs):
        events.append("dismiss")
        popup.alive = False
        user32.foreground = room.hwnd  # 카카오톡이 방 창으로 포커스를 넘겼다
        return 1

    with patched(
        IS_WINDOWS=True,
        user32=user32,
        kernel32=FakeKernel32(),
        dismiss_kakao_export_popups=fake_dismiss,
        _focus_once=lambda *a, **k: events.append("focus_once") or True,
        _load_pywinauto=lambda: (None, None),
    ):
        assert C.focus_window(room.hwnd) is True
    assert events == ["dismiss"], events


def test_export_chat_dismisses_popup_after_save():
    events = []

    class FakeDialog:
        class _Info:
            handle = 4242

        element_info = _Info()

    def fake_set_path(dialog, path):
        Path(path).write_text("2026-12-13 00:00:00, 이웃 : 안녕\n", encoding="utf-8")
        events.append("save")
        return "edit"

    with tempfile.TemporaryDirectory() as tmp:
        cfg = {
            "room_name": "",
            "export_dir": str(Path(tmp) / "exports"),
            "save_dialog_timeout_seconds": 1,
            "overwrite_confirm": False,
        }
        room = room_window()
        with patched(
            IS_WINDOWS=True,
            focus_window=lambda hwnd, *a, **k: True,
            _load_pywinauto=lambda: (object(), lambda *a, **k: None),
            wait_for_save_dialog=lambda *a, **k: FakeDialog(),
            set_save_path=fake_set_path,
            press_save=lambda dialog: "bm_click",
            wait_file_ready=lambda *a, **k: True,
            list_kakao_windows=lambda: [room.as_wininfo()],
            dismiss_kakao_export_popups=lambda attempts=2: (events.append(("dismiss", attempts)), 1)[1],
        ):
            target = C.export_chat(cfg, room.as_wininfo(), room_label="테스트방")

    assert target.name == "테스트방.txt", target
    assert events == ["save", ("dismiss", 2)], events


# --------------------------------------------------------------------------------------
# 5) 개인 방('나와의 채팅') 제외
# --------------------------------------------------------------------------------------
def test_exclude_room_keywords_skips_my_own_room():
    rooms = [
        room_window(1234, "김지훈"),
        room_window(1240, "AI로 돈 버는 사람들"),
        room_window(1250, "피클 오픈채팅 (3)"),
    ]
    windows = [win.as_wininfo() for win in rooms]

    assert [w.title for w in C.match_room_windows(windows, "*")] == ["AI로 돈 버는 사람들", "김지훈", "피클 오픈채팅 (3)"]
    picked = [w.title for w in C.match_room_windows(windows, "*", "김지훈")]
    assert picked == ["AI로 돈 버는 사람들", "피클 오픈채팅 (3)"], picked
    # 제외 목록이 비어 있으면 아무것도 빼지 않는다
    assert len(C.match_room_windows(windows, "*", "")) == 3
    assert C.is_excluded_room("김지훈", "김지훈, 나와의채팅") is True
    assert C.is_excluded_room("피클", "김지훈") is False


def test_config_default_has_exclude_room_keywords():
    cfg = copy.deepcopy(C.DEFAULT_CONFIG)
    assert cfg["exclude_room_keywords"] == ""
    loaded = C.load_config(Path(tempfile.gettempdir()) / "없는-config-파일.json")
    assert loaded is None  # 파일이 없으면 None (기본값 병합은 load_config 안에서)


# --------------------------------------------------------------------------------------
# 5-b) '이(가) 이미 있습니다 — 바꾸시겠습니까?' 확인 창 (v1.2.6)
# --------------------------------------------------------------------------------------
def test_stash_existing_export_moves_file_aside():
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "방.txt"
        target.write_text("예전 대화\n", encoding="utf-8")
        backup = C.stash_existing_export(target)
        assert backup == Path(tmp) / "방.txt.prev", backup
        assert not target.exists()
        assert backup.read_text(encoding="utf-8") == "예전 대화\n"
        # 파일이 없으면 아무 것도 하지 않는다
        assert C.stash_existing_export(target) is None
        # 실패했을 때는 되돌린다
        assert C.restore_stashed_export(backup, target) is True
        assert target.read_text(encoding="utf-8") == "예전 대화\n" and not backup.exists()


def _export_chat_with(tmp, *, press, wait_ready, overwrite_confirm=False):
    """가짜 대화상자로 export_chat 한 번 돌린다 (테스트 공통 준비)."""
    seen = {}

    class FakeDialog:
        class _Info:
            handle = 4242

        element_info = _Info()

    export_dir = Path(tmp) / "exports"
    export_dir.mkdir()
    target = export_dir / "테스트방.txt"
    target.write_text("예전 대화\n", encoding="utf-8")

    def fake_set_path(dialog, path):
        seen["파일 이름 칸 입력 때 남아 있나"] = Path(path).exists()
        return "edit"

    def fake_press(dialog):
        seen["저장 버튼 누를 때 남아 있나"] = target.exists()
        return press(dialog, target)

    cfg = {
        "room_name": "",
        "export_dir": str(export_dir),
        "save_dialog_timeout_seconds": 1,
        "overwrite_confirm": overwrite_confirm,
    }
    room = room_window()
    with patched(
        IS_WINDOWS=True,
        focus_window=lambda hwnd, *a, **k: True,
        _load_pywinauto=lambda: (object(), lambda *a, **k: None),
        wait_for_save_dialog=lambda *a, **k: FakeDialog(),
        set_save_path=fake_set_path,
        press_save=fake_press,
        wait_file_ready=lambda *a, **k: wait_ready(target),
        confirm_overwrite=lambda *a, **k: False,
        list_kakao_windows=lambda: [room.as_wininfo()],
        dismiss_kakao_export_popups=lambda attempts=2: 0,
    ):
        try:
            C.export_chat(cfg, room.as_wininfo(), room_label="테스트방")
        finally:
            pass
    return target, export_dir, seen


def test_export_chat_leaves_no_old_file_for_save_dialog():
    """저장 버튼을 누를 때 같은 이름 파일이 없어야 '이미 있습니다' 창이 뜨지 않는다."""

    def press(dialog, target):
        target.write_text("새 대화\n", encoding="utf-8")
        return "bm_click"

    with tempfile.TemporaryDirectory() as tmp:
        target, export_dir, seen = _export_chat_with(tmp, press=press, wait_ready=lambda t: True)
        assert seen["파일 이름 칸 입력 때 남아 있나"] is False, seen
        assert seen["저장 버튼 누를 때 남아 있나"] is False, seen
        assert target.read_text(encoding="utf-8") == "새 대화\n"
        assert not (export_dir / "테스트방.txt.prev").exists()


def test_export_chat_restores_previous_file_when_save_fails():
    """저장이 끝나지 않으면 치워 둔 예전 파일을 되돌려 둔다."""

    def press(dialog, target):
        return "bm_click"

    with tempfile.TemporaryDirectory() as tmp:
        try:
            _export_chat_with(tmp, press=press, wait_ready=lambda t: False)
            raise AssertionError("저장이 실패했는데 예외가 없습니다")
        except TimeoutError:
            pass
        export_dir = Path(tmp) / "exports"
        target = export_dir / "테스트방.txt"
        assert target.read_text(encoding="utf-8") == "예전 대화\n"
        assert not (export_dir / "테스트방.txt.prev").exists()


def test_confirm_overwrite_clicks_yes_on_save_as_confirm():
    clicked = []

    class FakeText:
        def __init__(self, hwnd, text):
            self.hwnd = hwnd
            self.text = text

        def window_text(self):
            return self.text

    class FakeButton:
        def exists(self, timeout=0.3):
            return True

        def click_input(self):
            clicked.append("yes")

    class FakeConfirm:
        class _Info:
            handle = 777
            process_id = 99

        element_info = _Info()

        def window_text(self):
            return "다른 이름으로 저장 확인"

        def children(self):
            return [FakeText(778, "예(Y)"), FakeText(779, "아니요(N)"), FakeText(780, "파일 이름 '테스트방.txt'이(가) 이미 있습니다. 바꾸시겠습니까?")]

        def child_window(self, **spec):
            label = str(spec.get("title_re") or spec.get("title") or "")
            if "예" in label or "Yes" in label:
                return FakeButton()
            raise RuntimeError("없음")

        def set_focus(self):
            pass

    with patched(
        _visible_dialogs=lambda Desktop, exclude_hwnd=None, class_name=None: [FakeConfirm()],
        _load_pywinauto=lambda: (object(), lambda *a, **k: None),
        user32=FakeUser32([]),
    ):
        assert C.confirm_overwrite(object(), {99}, skip_hwnd=4242, timeout=1.0) is True
    assert clicked == ["yes"], clicked


def test_confirm_overwrite_ignores_other_programs_dialog():
    """카카오톡 것이 아닌 다른 프로그램의 '이미 있습니다' 창은 누르지 않는다."""

    class ForeignDialog:
        class _Info:
            handle = 888
            process_id = 555

        element_info = _Info()

        def window_text(self):
            return "다른 이름으로 저장 확인"

        def children(self):
            return [FakeText(889, "이미 있습니다.")]

        def child_window(self, **spec):
            raise RuntimeError("없음")

        def set_focus(self):
            pass

    with patched(
        _visible_dialogs=lambda Desktop, exclude_hwnd=None, class_name=None: [ForeignDialog()],
        _load_pywinauto=lambda: (object(), lambda *a, **k: None),
        user32=FakeUser32([]),
    ):
        assert C.confirm_overwrite(object(), {99}, skip_hwnd=4242, timeout=0.6) is False


# --------------------------------------------------------------------------------------
# 6) 버전
# --------------------------------------------------------------------------------------
def test_version_is_1_2_6():
    assert C.VERSION == "1.2.9"


# --------------------------------------------------------------------------------------
# Windows CI(test_pc_agent_flow.py)에서도 같은 검증을 돌린다
# --------------------------------------------------------------------------------------
_CHECK_FUNCTIONS = [
    test_detects_export_popup_by_title,
    test_detects_titleless_popup_with_confirm_button,
    test_detects_popup_with_room_name_suffix,
    test_never_detects_chat_rooms_or_main_window,
    test_never_detects_save_dialog_or_overwrite_confirm,
    test_never_detects_export_in_progress_with_cancel,
    test_find_export_popups_scans_untitled_kakao_windows,
    test_close_clicks_confirm_button_first,
    test_close_falls_back_to_wm_close,
    test_no_global_keys_when_focus_is_not_ours,
    test_close_returns_empty_when_everything_fails,
    test_dismiss_never_touches_chat_room_windows,
    test_dismiss_retries_when_popup_stays,
    test_dismiss_survives_errors,
    test_dismiss_without_popups_costs_nothing,
    test_detects_custom_popup_holding_foreground_without_child_text,
    test_detects_small_dialog_without_child_text_even_if_not_foreground,
    test_custom_popup_never_matches_chat_rooms_main_or_hidden_windows,
    test_custom_popup_never_matches_big_untitled_window_without_focus,
    test_close_custom_popup_uses_wm_close,
    test_close_custom_popup_clicks_confirm_area_when_wm_close_ignored,
    test_dismiss_closes_foreground_custom_popup_and_keeps_room,
    test_close_foreground_kakao_popup_leaves_chat_room_alone,
    test_focus_window_closes_foreground_custom_popup_and_retries,
    test_run_once_dismisses_popups_before_rooms,
    test_focus_window_dismisses_popup_before_giving_up,
    test_focus_window_succeeds_when_popup_dismissal_brings_room_forward,
    test_export_chat_dismisses_popup_after_save,
    test_stash_existing_export_moves_file_aside,
    test_export_chat_leaves_no_old_file_for_save_dialog,
    test_export_chat_restores_previous_file_when_save_fails,
    test_confirm_overwrite_clicks_yes_on_save_as_confirm,
    test_confirm_overwrite_ignores_other_programs_dialog,
    test_exclude_room_keywords_skips_my_own_room,
    test_config_default_has_exclude_room_keywords,
    test_version_is_1_2_6,
]


def _fresh_collector():
    """collector 모듈을 collector.py 파일 그대로의 상태로 되돌린다.

    이 파일은 `python -m pytest tests` 로도 돌고, tests/test_pc_agent_flow.py 가 불러
    함께 돌리기도 한다. 흐름 검증은 돌아가면서 collector 모듈의 값(IS_WINDOWS,
    enum_windows, export_chat, requests …)을 가짜로 바꿔 끼우므로, 그 값이 남아 있으면
    여기 검증이 엉뚱한 함수를 불러 실패한다(예: enum_windows(include_untitled=…) TypeError,
    fake_export 의 cfg["_export_file"] KeyError). 그래서 검증마다 파일에서 다시 읽어
    원래 상태에서 시작한다.
    """
    try:
        return importlib.reload(C)
    except Exception:  # noqa: BLE001 — 다시 읽지 못하면 지금 모듈로 그대로 검증한다
        return C


def run_checks() -> list:
    """(이름, 통과, 상세) 목록 — tests/test_pc_agent_flow.py 가 불러 함께 실행한다."""
    results = []
    for func in _CHECK_FUNCTIONS:
        _fresh_collector()  # 다른 검증 파일이 바꿔 둔 모듈 값을 걷어낸다
        try:
            func()
            results.append((f"팝업: {func.__name__}", True, None))
        except Exception as exc:  # noqa: BLE001
            results.append((f"팝업: {func.__name__}", False, repr(exc)))
    _fresh_collector()  # 끝난 뒤에도 깨끗한 collector 모듈을 남긴다
    return results


if __name__ == "__main__":
    rows = run_checks()
    for name, ok, detail in rows:
        print(("[PASS] " if ok else "[FAIL] ") + name)
        if not ok:
            print("        detail:", detail)
    passed = sum(1 for _n, ok, _d in rows if ok)
    print(f"\n{passed}/{len(rows)} 통과")
    sys.exit(0 if passed == len(rows) else 1)

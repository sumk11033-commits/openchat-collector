#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
오픈카톡 수집기 — PC(Windows) 에이전트  v1.1.1
==================================================

카카오톡 PC 창에서 지정한 오픈채팅방을 찾아  Ctrl+S  ("대화 내용 저장")로 대화를 텍스트로
저장하고, 지난번에 보낸 지점 이후에 새로 생긴 줄만 Cloudflare Worker(/ingest)로 보냅니다.

여러 방 한꺼번에 (v1.1.0)
------------------------
  · room_title_keyword 에 쉼표로 키워드를 여러 개 적으면  (예: "피클, 뮤즈, AI로 돈")
    키워드마다 맞는 창을 중복 없이 모아  1번방 → 2번방 → …  순서로 차례로 수집합니다.
  · 키워드를 비우거나 "*" 로 두면 지금 열려 있는 카카오톡 채팅방(메인 창 제외)을 전부 수집합니다.
  · room_name 을 비워 두면 방마다 창 제목을 그대로 방 이름으로 써서 따로따로 쌓입니다.

사용법
------
  OpenChatCollector.exe                  설정이 없으면 대화형으로 만들고, 그 뒤 주기적으로 수집
  OpenChatCollector.exe --once           한 번만 수집하고 종료
  OpenChatCollector.exe --setup          설정(config.json)을 다시 만들기
  OpenChatCollector.exe --list-windows   지금 열려 있는카카오톡 창 제목 보기 (방 이름 확인용)
  OpenChatCollector.exe --selftest       설치 환경 점검 (카카오톡을 조작하지 않음)
  OpenChatCollector.exe --verbose        자세한 로그

준비물
------
  1) 카카오톡 PC 에 로그인되어 있어야 합니다.
  2) 수집할 오픈채팅방 창을 열어 두세요(최소화는 괜찮습니다).
  3) 화면 잠금이 풀린 상태여야 합니다. 잠긴 화면에서는 저장 대화상자를 조작할 수 없습니다.

파일
----
  config.json   설정 (처음 실행 때 만들어집니다. 토큰이 들어 있으니 공유하지 마세요)
  state.json    방마다 어디까지 보냈는지 기록
  exports/      카카오톡이 저장한 대화 텍스트
  collector.log 실행 기록
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import logging
import logging.handlers
import os
import platform
import re
import sys
import time
import traceback
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

APP_NAME = "OpenChatCollector"
VERSION = "1.1.1"
IS_WINDOWS = os.name == "nt"

# 창 상태·포커스 관련 상수 (Windows 가 아니어도 이름은 있어야 테스트·검증이 쉽다)
SW_SHOW = 5
SW_RESTORE = 9
GA_ROOT = 2
VK_MENU = 0x12  # Alt 키 — 포커스 잠금(ForegroundLockTimeout)을 푸는 데 쓴다
KEYEVENTF_KEYUP = 0x0002

# 카카오톡 메인 창 제목(방 창과 구분하기 위해 제외)
KAKAO_MAIN_TITLES = {"카카오톡", "kakaotalk", "kakaotalk pc", "친구", "채팅"}

DEFAULT_CONFIG = {
    "worker_url": "",
    "ingest_token": "",
    "room_title_keyword": "",
    "room_name": "",
    "interval_minutes": 10,
    "idle_seconds_before_capture": 5,
    "idle_max_wait_seconds": 60,
    "export_dir": "./exports",
    "chunk_size": 100,
    "max_lines_per_run": 5000,
    "save_dialog_timeout_seconds": 25,
    "overwrite_confirm": True,
    "state_file": "./state.json",
}

log = logging.getLogger("collector")


# --------------------------------------------------------------------------------------
# 경로·로그
# --------------------------------------------------------------------------------------
_DATA_DIR: Optional[Path] = None


def app_dir() -> Path:
    """exe(또는 .py)가 있는 폴더."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def data_dir() -> Path:
    """설정·상태·로그를 두는 폴더. exe 폴더에 쓸 수 없으면 %LOCALAPPDATA% 로 물러난다."""
    global _DATA_DIR
    if _DATA_DIR is not None:
        return _DATA_DIR
    base = app_dir()
    try:
        base.mkdir(parents=True, exist_ok=True)
        probe = base / f".write-test-{os.getpid()}"
        probe.write_text("x", encoding="utf-8")
        probe.unlink()
        _DATA_DIR = base
    except Exception:  # noqa: BLE001  (권한 없는 폴더에 exe 를 둔 경우)
        fallback = Path(os.environ.get("LOCALAPPDATA") or str(Path.home())) / APP_NAME
        fallback.mkdir(parents=True, exist_ok=True)
        _DATA_DIR = fallback
    return _DATA_DIR


def config_path() -> Path:
    return data_dir() / "config.json"


def resolve_path(value: str) -> Path:
    p = Path(os.path.expandvars(str(value))).expanduser()
    if not p.is_absolute():
        p = (data_dir() / p).resolve()
    return p


def setup_logging(verbose: bool = False) -> None:
    log.setLevel(logging.DEBUG if verbose else logging.INFO)
    log.handlers.clear()

    fmt = logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")

    console = logging.StreamHandler(stream=sys.stdout)
    console.setFormatter(fmt)
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    log.addHandler(console)

    try:
        file_handler = logging.handlers.RotatingFileHandler(
            data_dir() / "collector.log", maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(fmt)
        file_handler.setLevel(logging.DEBUG)
        log.addHandler(file_handler)
    except Exception as exc:  # noqa: BLE001
        log.warning("로그 파일을 열지 못했습니다: %s", exc)


# --------------------------------------------------------------------------------------
# 설정
# --------------------------------------------------------------------------------------
def load_config(path: Optional[Path] = None) -> Optional[dict]:
    path = path or config_path()
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        log.error("config.json 을 읽지 못했습니다 (%s): %s", path, exc)
        return None
    cfg = dict(DEFAULT_CONFIG)
    cfg.update({k: v for k, v in raw.items() if v is not None})
    # 손으로 고친 config.json 의 worker_url 끝에 '/' 가 남아 있어도 /ingest 가 깨지지 않게
    cfg["worker_url"] = normalize_worker_url(str(cfg.get("worker_url") or ""))
    return cfg


def save_config(cfg: dict, path: Optional[Path] = None) -> Path:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def normalize_worker_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if url and not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    return url


def _ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        answer = input(f"{prompt}{suffix}: ").strip()
    except EOFError:
        answer = ""
    return answer or default


def _ask_int(prompt: str, default: int, low: int, high: int) -> int:
    while True:
        raw = _ask(prompt, str(default))
        try:
            value = int(str(raw).strip())
        except ValueError:
            print("  숫자로 입력해 주세요.")
            continue
        if low <= value <= high:
            return value
        print(f"  {low} ~ {high} 사이로 입력해 주세요.")


def interactive_setup(base: Optional[dict] = None) -> dict:
    base = dict(base or DEFAULT_CONFIG)
    print()
    print("=" * 68)
    print(f" {APP_NAME} 설정 만들기")
    print("=" * 68)
    print(" GitHub 저장소 README 의 3단계 값을 그대로 넣으시면 됩니다.")
    print()
    while True:
        url = normalize_worker_url(_ask("① Worker URL", normalize_worker_url(str(base.get("worker_url") or ""))))
        if url.startswith("https://") or url.startswith("http://"):
            break
        print("  https:// 로 시작하는 주소를 넣어 주세요.")
    print("  (주소 끝에 / 가 붙어 있어도 알아서 정리합니다)")
    token = _ask("② INGEST_TOKEN (GitHub Secrets 에 넣은 값과 같게)")
    print()
    print(" ③ 은 카카오톡 채팅 창 제목에 들어 있는 글자입니다.  예) 피클, 뮤즈, AI로 돈")
    print("    쉼표(,)로 여러 방을 적을 수 있고, 비우거나 * 로 두면 열려 있는 채팅방을 전부 모읍니다.")
    keyword = _ask(
        "③ 방 제목 키워드 (쉼표로 여러 개 가능, 비우면 열린 채팅방 전부 수집)",
        str(base.get("room_title_keyword") or ""),
    )
    print(" ④ 는 서버에 쌓일 방 이름입니다. 방마다 창 제목 그대로 두려면 그냥 엔터를 누르세요.")
    room_name = _ask(
        "④ 서버에 기록할 방 이름 (비우면 각 방 제목 그대로 — 다중 방은 비워두기 권장)",
        str(base.get("room_name") or ""),
    )
    interval = _ask_int("⑤ 수집 주기(분)", int(base.get("interval_minutes") or 10), 1, 1440)
    export_dir = _ask("⑥ 대화를 저장할 폴더", str(base.get("export_dir") or "./exports"))

    cfg = dict(base)
    cfg.update(
        {
            "worker_url": url,
            "ingest_token": token.strip(),
            "room_title_keyword": keyword.strip(),
            "room_name": room_name.strip(),
            "interval_minutes": interval,
            "export_dir": export_dir,
        }
    )
    path = save_config(cfg)
    print()
    print(f"수집 범위: {describe_room_mode(cfg.get('room_title_keyword'))}")
    print(f"저장했습니다: {path}")
    print("이 파일에는 토큰이 들어 있습니다. 남에게 보내지 마세요.")
    print()
    return cfg


def validate_config(cfg: dict) -> list:
    problems = []
    if not cfg.get("worker_url"):
        problems.append("worker_url 이 비어 있습니다.")
    if not cfg.get("ingest_token"):
        problems.append("ingest_token 이 비어 있습니다.")
    # room_title_keyword 는 비어 있어도 된다 — 그때는 열려 있는 채팅방을 전부 수집한다.
    try:
        if int(cfg.get("interval_minutes") or 0) < 1:
            problems.append("interval_minutes 는 1 이상이어야 합니다.")
    except (TypeError, ValueError):
        problems.append("interval_minutes 가 숫자가 아닙니다.")
    return problems


# --------------------------------------------------------------------------------------
# 상태
# --------------------------------------------------------------------------------------
def load_state(cfg: dict) -> dict:
    path = resolve_path(cfg.get("state_file") or "./state.json")
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict) and isinstance(data.get("rooms"), dict):
                return data
        except Exception as exc:  # noqa: BLE001
            log.warning("state.json 을 읽지 못해 새로 시작합니다: %s", exc)
    return {"version": 1, "rooms": {}}


def save_state(cfg: dict, state: dict) -> None:
    path = resolve_path(cfg.get("state_file") or "./state.json")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# --------------------------------------------------------------------------------------
# Windows API
# --------------------------------------------------------------------------------------
if IS_WINDOWS:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.AttachThreadInput.restype = wintypes.BOOL
    user32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetLastInputInfo.argtypes = [ctypes.c_void_p]
    user32.GetLastInputInfo.restype = wintypes.BOOL
    user32.SendMessageW.argtypes = [wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = ctypes.c_void_p
    user32.GetDlgItem.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetDlgItem.restype = wintypes.HWND
    user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    user32.OpenInputDesktop.restype = wintypes.HANDLE
    user32.CloseDesktop.argtypes = [wintypes.HANDLE]
    user32.CloseDesktop.restype = wintypes.BOOL
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    # keybd_event(BYTE bVk, BYTE bScan, DWORD dwFlags, ULONG_PTR dwExtraInfo)
    user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_void_p]
    user32.keybd_event.restype = None

    kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    DESKTOP_READOBJECTS = 0x0001
    BM_CLICK = 0x00F5
    IDOK = 1


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


@dataclass
class WinInfo:
    hwnd: int
    title: str
    class_name: str
    pid: int
    process: str
    minimized: bool = False


def process_name(pid: int) -> str:
    if not IS_WINDOWS or not pid:
        return ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return os.path.basename(buffer.value)
        return ""
    finally:
        kernel32.CloseHandle(handle)


def enum_windows() -> list:
    """보이는 최상위 창 목록."""
    if not IS_WINDOWS:
        return []
    found = []

    def callback(hwnd, lparam):  # noqa: ARG001
        try:
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            title_buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, title_buf, length + 1)
            class_buf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, class_buf, 256)
            pid = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            found.append(
                WinInfo(
                    hwnd=int(hwnd) if hwnd else 0,
                    title=title_buf.value,
                    class_name=class_buf.value,
                    pid=int(pid.value),
                    process=process_name(int(pid.value)),
                    minimized=bool(user32.IsIconic(hwnd)),
                )
            )
        except Exception:  # noqa: BLE001
            pass
        return True

    user32.EnumWindows(WNDENUMPROC(callback), 0)
    return found


def idle_seconds() -> float:
    """마우스·키보드 입력이 없는 시간(초)."""
    if not IS_WINDOWS:
        return 9999.0
    info = LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(info)
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return 9999.0
    tick = kernel32.GetTickCount() & 0xFFFFFFFF
    diff = (tick - info.dwTime) & 0xFFFFFFFF  # 49일 넘게 켜져 있어도 안전
    return diff / 1000.0


def is_session_locked() -> bool:
    """화면이 잠겨 있으면 True (그 상태에서는 저장 대화상자를 조작할 수 없다)."""
    if not IS_WINDOWS:
        return False
    handle = user32.OpenInputDesktop(0, False, DESKTOP_READOBJECTS)
    if handle:
        user32.CloseDesktop(handle)
        return False
    return True


def is_kakao_window(win: WinInfo) -> bool:
    return win.process.lower() in ("kakaotalk.exe",) or "kakao" in win.class_name.lower()


def clean_room_title(title: str) -> str:
    """창 제목에서 안읽음 표시 등을 걷어낸다:  '방이름 (3)' → '방이름'."""
    text = re.sub(r"\s*[\(\[]\d+[\)\]]\s*$", "", title.strip())
    text = re.sub(r"\s*-\s*(KakaoTalk|카카오톡)\s*$", "", text, flags=re.I)
    return text.strip()


#: room_title_keyword 를 이렇게 두면 '지금 열려 있는 채팅방 전부'를 수집한다.
ALL_ROOMS_TOKENS = {"", "*"}


def parse_room_keywords(value) -> list:
    """방 제목 키워드 여러 개를 목록으로: '피클, 뮤즈,AI로 돈' → ['피클', '뮤즈', 'AI로 돈'].

    빈토막과 '*' 는 버리고, 같은 키워드(대소문자 무시)는 한 번만 남긴다(적은 순서는 그대로).
    """
    out: list = []
    seen = set()
    for part in re.split(r"[,;\n]+", str(value or "")):
        keyword = part.strip()
        if not keyword or keyword == "*":
            continue
        lowered = keyword.lower()
        if lowered in seen:
            continue
        seen.add(lowered)
        out.append(keyword)
    return out


def collects_all_rooms(value) -> bool:
    """키워드가 비었거나 '*' 이면 열려 있는 채팅방을 전부 수집한다."""
    return str(value or "").strip().lower() in ALL_ROOMS_TOKENS


def describe_room_mode(value) -> str:
    """로그·설정 화면에 쓸 수집 범위 설명."""
    if collects_all_rooms(value):
        return "열려 있는 모든 채팅방"
    keywords = parse_room_keywords(value)
    return " + ".join(f"'{k}'" for k in keywords)


def room_title_of(win: WinInfo) -> str:
    """창 제목에서 안읽음 숫자·'카카오톡' 꼬리를 걷어낸 방 이름."""
    return clean_room_title(win.title) or (win.title or "").strip()


def is_chat_room_window(win: WinInfo) -> bool:
    """수집 대상이 될 수 있는 카카오톡 채팅방 창인지(메인 창·빈 제목 제외)."""
    if not is_kakao_window(win):
        return False
    title = (win.title or "").strip()
    if not title:
        return False
    return title.lower() not in KAKAO_MAIN_TITLES


def _window_identity(win: WinInfo) -> str:
    return f"hwnd:{win.hwnd}" if win.hwnd else "title:" + (win.title or "").lower()


def match_room_windows(windows: list, keyword_value) -> list:
    """키워드에 맞는 카카오톡 채팅방 창을 중복 없이, 키워드 순서대로 모은다.

    - 키워드가 비었거나 '*' 이면 열린 채팅방 전부(제목 순으로 같은 순서가 나오게 정렬)
    - 키워드가 여러 개면 적은 순서대로, 키워드마다 제목이 정확히 같은 창을 먼저
    - 한 창이 두 키워드에 걸려도 한 번만(1번방 → 2번방 → …)
    """
    rooms = [win for win in windows if is_chat_room_window(win)]
    if collects_all_rooms(keyword_value):
        return sorted(rooms, key=lambda win: (room_title_of(win).lower(), win.title))

    picked: list = []
    seen = set()
    for keyword in parse_room_keywords(keyword_value):
        needle = keyword.lower()
        matched = []
        for win in rooms:
            title_l = (win.title or "").lower()
            if needle not in title_l:
                continue
            exact = 0 if room_title_of(win).lower() == needle else 1
            matched.append((exact, len(win.title), win))
        matched.sort(key=lambda item: (item[0], item[1]))
        for _, _, win in matched:
            ident = _window_identity(win)
            if ident in seen:
                continue
            seen.add(ident)
            picked.append(win)
    return picked


def find_room_windows(keyword_value=None) -> list:
    """지금 열려 있는 창 중에서 수집할 방들을 고른다."""
    return match_room_windows(enum_windows(), keyword_value)


def find_chat_window(keyword: str) -> Optional[WinInfo]:
    """제목에 keyword 가 들어 있는 카카오톡 채팅 창 하나(가장 잘 맞는 창)."""
    found = find_room_windows(keyword)
    return found[0] if found else None


def list_kakao_windows() -> list:
    return [w for w in enum_windows() if is_kakao_window(w)]


def window_info(hwnd: int) -> Optional[WinInfo]:
    """hwnd 하나의 제목·클래스·프로세스 (로그·안내 문구용)."""
    if not IS_WINDOWS or not hwnd:
        return None
    try:
        if not user32.IsWindow(hwnd):
            return None
        length = user32.GetWindowTextLengthW(hwnd)
        title = ""
        if length > 0:
            title_buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, title_buf, length + 1)
            title = title_buf.value
        class_buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_buf, 256)
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return WinInfo(
            hwnd=int(hwnd),
            title=title,
            class_name=class_buf.value,
            pid=int(pid.value),
            process=process_name(int(pid.value)),
            minimized=bool(user32.IsIconic(hwnd)),
        )
    except Exception as exc:  # noqa: BLE001
        log.debug("창 정보를 읽지 못했습니다(0x%x): %s", hwnd, exc)
        return None


def is_foreground_window(hwnd: int) -> bool:
    """이 창(또는 그 최상위 창)이 지금 포커스를 잡고 있는지."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        foreground = user32.GetForegroundWindow()
        if not foreground:
            return False
        return user32.GetAncestor(foreground, GA_ROOT) == user32.GetAncestor(hwnd, GA_ROOT)
    except Exception:  # noqa: BLE001
        return False


def tap_alt_key() -> bool:
    """Alt 키를 눌렀다 떼 Windows 포커스 잠금(ForegroundLockTimeout)을 푼다.

    백그라운드에서 오래(기본 30분 대기 뒤) 돌던 프로세스가 SetForegroundWindow 만 부르면
    Windows 가 창 전환을 막는다. 마지막 입력이 있었다는 신호를 만들어 주면 풀린다.
    """
    if not IS_WINDOWS:
        return False
    try:
        user32.keybd_event(VK_MENU, 0, 0, None)  # Alt 누름
        time.sleep(0.02)
        user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, None)  # Alt 뗌
        time.sleep(0.02)
        return True
    except Exception as exc:  # noqa: BLE001
        log.debug("Alt 키 입력 실패(포커스 잠금이 남을 수 있습니다): %s", exc)
        return False


def pywinauto_set_focus(hwnd: int) -> bool:
    """폴백: pywinauto 로 창을 직접 잡아 포커스를 준다(focus_window 가 1회만 부른다)."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        try:
            from pywinauto import Application  # noqa: WPS433
        except Exception:  # noqa: BLE001
            from pywinauto.application import Application  # noqa: WPS433
        app = Application(backend="win32").connect(handle=hwnd)
        app.top_window().set_focus()
        return True
    except Exception as exc:  # noqa: BLE001
        log.debug("pywinauto set_focus 폴백 실패: %s", exc)
        return False


def focus_window(hwnd: int, settle: float = 0.6, attempts: int = 3) -> bool:
    """창을 앞으로 꺼내 포커스를 준다. 안 되면 몇 번 다시 시도하고, 마지막에 pywinauto 로 1회 더."""
    if not IS_WINDOWS:
        return False
    for attempt in range(1, attempts + 1):
        if _focus_once(hwnd, settle):
            return True
        log.debug("창 포커스 %d/%d회 실패 — 다시 시도", attempt, attempts)
        time.sleep(0.4)

    if pywinauto_set_focus(hwnd):
        time.sleep(settle)
        if is_foreground_window(hwnd):
            log.debug("pywinauto set_focus 로 포커스를 잡았습니다.")
            return True
    log.debug("창 포커스를 잡지 못했습니다(0x%x).", hwnd)
    return False


def _focus_once(hwnd: int, settle: float = 0.6) -> bool:
    """창을 한 번 앞으로 꺼내 본다: 복원 → Alt 키로 포커스 잠금 해제 → 스레드 붙여 SetForegroundWindow."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        # 1) 최소화면 되살리고, 아니면 보이기만 한다.
        user32.ShowWindow(hwnd, SW_RESTORE if user32.IsIconic(hwnd) else SW_SHOW)
    except Exception as exc:  # noqa: BLE001
        log.debug("ShowWindow 실패: %s", exc)
    time.sleep(0.25)

    # 2) Alt 키를 눌렀다 떼 포커스 잠금을 풀고, 스레드를 붙여 창을 맨 앞으로.
    tap_alt_key()

    foreground = user32.GetForegroundWindow()
    current_tid = kernel32.GetCurrentThreadId()
    attached = []
    for target in (foreground, hwnd):
        tid = user32.GetWindowThreadProcessId(target, None) if target else 0
        if tid and tid != current_tid:
            if user32.AttachThreadInput(current_tid, tid, True):
                attached.append(tid)
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        for tid in attached:
            user32.AttachThreadInput(current_tid, tid, False)
    time.sleep(settle)
    return is_foreground_window(hwnd)


def describe_foreground_window() -> str:
    """지금 포커스를 잡고 있는 창을 사람이 읽을 수 있게 (안내 문구용)."""
    if not IS_WINDOWS:
        return ""
    try:
        if is_session_locked():
            return "화면이 잠겨 있습니다"
        hwnd = int(user32.GetForegroundWindow() or 0)
        if not hwnd:
            return "포그라운드 창이 없습니다(화면 잠금·절전일 수 있습니다)"
        info = window_info(hwnd)
        if info is None:
            return ""
        if (info.process or "").lower() == "lockapp.exe":
            return "화면이 잠겨 있습니다(LockApp)"
        title = (info.title or "").strip()
        label = f"'{title}'" if title else f"클래스 {info.class_name}"
        if info.process:
            label += f" [{info.process}]"
        return f"지금 포커스를 잡고 있는 창: {label}"
    except Exception:  # noqa: BLE001
        return ""


def focus_failure_message(hwnd: int = 0) -> str:
    """포커스를 못 잡았을 때 로그·화면에 남길 안내 (잠금·절전 안내 포함)."""
    if hwnd and IS_WINDOWS:
        try:
            if not user32.IsWindow(hwnd):
                return "카카오톡 창이 닫혔거나 찾을 수 없습니다. 그 방 창을 다시 열어 주세요. 이번 회차는 건너뜁니다."
        except Exception:  # noqa: BLE001
            pass
    detail = describe_foreground_window()
    if detail:
        reason = detail
    else:
        reason = "다른 창이 포커스를 잡고 있을 수 있습니다"
    return (
        f"카카오톡 창을 앞으로 꺼내지 못했습니다({reason}). "
        "PC 화면 잠금이나 절전 상태가 켜져 있으면 해제해 주세요. "
        "이번 회차는 건너뜁니다."
    )


# --------------------------------------------------------------------------------------
# pywinauto (대화상자 조작)
# --------------------------------------------------------------------------------------
_pywinauto_error = ""


def _load_pywinauto():
    global _pywinauto_error
    try:
        from pywinauto import Desktop  # noqa: WPS433
        from pywinauto.keyboard import send_keys  # noqa: WPS433

        return Desktop, send_keys
    except Exception as exc:  # noqa: BLE001
        _pywinauto_error = str(exc)
        return None, None


def _escape_send_keys(text: str) -> str:
    specials = set("+^%~(){}[]")
    return "".join(f"{{{ch}}}" if ch in specials else ch for ch in text)


def _visible_dialogs(Desktop, class_name: str = "", exclude_hwnd: int = 0) -> list:
    out = []
    for win in Desktop(backend="win32").windows():
        try:
            if not win.is_visible():
                continue
            info = win.element_info
            if class_name and info.class_name != class_name:
                continue
            if exclude_hwnd and int(info.handle or 0) == exclude_hwnd:
                continue
            out.append(win)
        except Exception:  # noqa: BLE001
            continue
    return out


def wait_for_save_dialog(Desktop, kakao_pids: set, timeout: float):
    """Ctrl+S 뒤에 뜨는 '대화 내용 저장' 대화상자를 기다린다."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        for win in _visible_dialogs(Desktop, class_name="#32770"):
            try:
                if kakao_pids and win.element_info.process_id not in kakao_pids:
                    continue
                title = (win.window_text() or "").strip()
                if any(k in title for k in ("저장", "Save", "save")):
                    return win
            except Exception:  # noqa: BLE001
                continue
        time.sleep(0.3)
    return None


def _find_filename_edit(dlg):
    """저장 대화상자의 '파일 이름' 입력칸(가장 아래쪽 Edit)."""
    best = None
    try:
        edits = dlg.descendants(class_name="Edit")
    except Exception:  # noqa: BLE001
        edits = []
    for edit in edits:
        try:
            if not edit.is_visible():
                continue
            top = edit.rectangle().top
            if best is None or top > best[0]:
                best = (top, edit)
        except Exception:  # noqa: BLE001
            continue
    return best[1] if best else None


def set_save_path(dlg, path: str) -> str:
    """파일 이름 칸에 저장 경로를 넣는다. 성공한 방법을 문자열로 돌려준다."""
    _, send_keys = _load_pywinauto()
    edit = _find_filename_edit(dlg)
    if edit is not None:
        try:
            edit.set_edit_text(path)
            time.sleep(0.15)
            if (edit.window_text() or "").strip() == path:
                return "edit"
            log.debug("파일 이름 칸 값이 다릅니다: %r", edit.window_text())
        except Exception as exc:  # noqa: BLE001
            log.debug("set_edit_text 실패: %s", exc)
    # 두 번째 방법: Alt+N(파일 이름 칸) 으로 이동해 입력
    try:
        dlg.set_focus()
        send_keys("%n")
        time.sleep(0.2)
        send_keys("^a")
        send_keys(_escape_send_keys(path), with_spaces=True, pause=0.01)
        return "keyboard"
    except Exception as exc:  # noqa: BLE001
        log.debug("키보드 입력 실패: %s", exc)
    return ""


def press_save(dlg) -> str:
    """저장(S) 버튼을 누른다. (마우스를 움직이지 않는 방법을 먼저 시도)"""
    _, send_keys = _load_pywinauto()
    try:
        hwnd = int(dlg.element_info.handle)
        button = user32.GetDlgItem(hwnd, IDOK)  # 대화상자의 기본 버튼 = 저장(S)
        if button:
            user32.SendMessageW(button, BM_CLICK, 0, 0)
            time.sleep(0.5)
            if not dlg.exists(timeout=0.3):
                return "bm_click"
            try:
                if not dlg.is_enabled():
                    # 덮어쓰기 확인창이 떠서 부모 창이 잠긴 상태
                    return "bm_click_confirm"
            except Exception:  # noqa: BLE001
                pass
    except Exception as exc:  # noqa: BLE001
        log.debug("BM_CLICK 실패: %s", exc)

    for spec in (
        {"title": "저장(&S)", "class_name": "Button"},
        {"title": "저장(S)", "class_name": "Button"},
        {"title": "저장", "class_name": "Button"},
        {"title": "&Save", "class_name": "Button"},
        {"title": "Save", "class_name": "Button"},
        {"title_re": "^(저장|Save)", "class_name": "Button"},
    ):
        try:
            button = dlg.child_window(**spec)
            if button.exists(timeout=0.3):
                button.click_input()
                return "button"
        except Exception:  # noqa: BLE001
            continue

    try:
        dlg.set_focus()
        send_keys("{ENTER}")
        return "enter"
    except Exception as exc:  # noqa: BLE001
        log.debug("Enter 입력 실패: %s", exc)
    return ""


def confirm_overwrite(Desktop, kakao_pids: set, skip_hwnd: int, timeout: float = 8.0) -> bool:
    """'이미 같은 이름의 파일이 있습니다. 덮어쓰시겠습니까?' → 예."""
    _, send_keys = _load_pywinauto()
    deadline = time.time() + timeout
    while time.time() < deadline:
        for win in _visible_dialogs(Desktop, exclude_hwnd=skip_hwnd):
            try:
                if kakao_pids and win.element_info.process_id not in kakao_pids:
                    continue
                texts = [win.window_text() or ""]
                try:
                    texts += [child.window_text() or "" for child in win.children()]
                except Exception:  # noqa: BLE001
                    pass
                blob = " ".join(texts)
                if not (
                    "덮어쓰" in blob
                    or "덮어쓰시겠" in blob
                    or "already exists" in blob.lower()
                    or "이미" in blob and "있습니다" in blob
                ):
                    continue
                log.info("덮어쓰기 확인 창을 찾았습니다: %s", blob.strip()[:80])
                for spec in (
                    {"title_re": "^(예|&?Yes)", "class_name": "Button"},
                    {"title": "예(&Y)", "class_name": "Button"},
                    {"title": "예(Y)", "class_name": "Button"},
                ):
                    try:
                        button = win.child_window(**spec)
                        if button.exists(timeout=0.3):
                            button.click_input()
                            time.sleep(0.3)
                            return True
                    except Exception:  # noqa: BLE001
                        continue
                try:
                    win.set_focus()
                    send_keys("%y")
                    return True
                except Exception:  # noqa: BLE001
                    send_keys("{ENTER}")
                    return True
            except Exception:  # noqa: BLE001
                continue
        time.sleep(0.2)
    return False


# --------------------------------------------------------------------------------------
# 대화 내보내기
# --------------------------------------------------------------------------------------
def safe_filename(name: str, limit: int = 40) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", name).strip(" ._")
    return (cleaned[:limit] or "chat").strip(" ._")


def file_signature(path: Path):
    try:
        st = path.stat()
        return (int(st.st_size), int(st.st_mtime_ns))
    except OSError:
        return None


def wait_file_ready(path: Path, before, timeout: float = 40.0) -> bool:
    """저장이 끝날 때까지(크기·수정시각이 두 번 연속 같을 때까지) 기다린다."""
    deadline = time.time() + timeout
    last = None
    stable = 0
    while time.time() < deadline:
        sig = file_signature(path)
        if sig is not None and sig != before:
            if sig == last:
                stable += 1
                if stable >= 2:
                    return True
            else:
                last = sig
                stable = 0
        time.sleep(0.4)
    return False


def export_chat(cfg: dict, win: WinInfo, room_label: str = "") -> Path:
    """창을 포커스하고 Ctrl+S 로 대화를 파일에 저장한 뒤 경로를 돌려준다.

    room_label 을 주면 그 이름으로 파일을 만든다(여러 방을 돌릴 때 방마다 다른 파일).
    """
    Desktop, send_keys = _load_pywinauto()
    if Desktop is None:
        raise RuntimeError(f"pywinauto 를 불러오지 못했습니다: {_pywinauto_error}")

    room_title = (
        (room_label or "").strip()
        or (cfg.get("room_name") or "").strip()
        or clean_room_title(win.title)
        or room_title_of(win)
    )
    export_dir = resolve_path(cfg.get("export_dir") or "./exports")
    export_dir.mkdir(parents=True, exist_ok=True)
    target = export_dir / f"{safe_filename(room_title)}.txt"
    before = file_signature(target)

    if not focus_window(win.hwnd):
        # 엉뚱한 창에 Ctrl+S 를 보내지 않는다(다른 프로그램을 저장할 수 있음)
        raise RuntimeError(focus_failure_message(win.hwnd))
    time.sleep(0.5)

    log.debug("Ctrl+S 전송 → '%s'", win.title)
    send_keys("^s")

    kakao_pids = {w.pid for w in list_kakao_windows()} | {win.pid}
    timeout = float(cfg.get("save_dialog_timeout_seconds") or 25)
    dialog = wait_for_save_dialog(Desktop, kakao_pids, timeout)
    if dialog is None:
        raise TimeoutError(
            "'대화 내용 저장' 대화상자가 뜨지 않았습니다. "
            "카카오톡 채팅 창이 맞는지, 화면 잠금이 풀려 있는지 확인해 주세요. "
            "(카카오톡을 새로 켠 뒤 그 방 창을 한 번 열어 두면 대화상자 위치가 초기화됩니다)"
        )

    method = set_save_path(dialog, str(target))
    log.debug("저장 경로 입력 방법: %s", method or "실패")
    time.sleep(0.3)

    dialog_hwnd = int(dialog.element_info.handle)
    pressed = press_save(dialog)
    log.debug("저장 버튼 누른 방법: %s", pressed or "실패")

    if cfg.get("overwrite_confirm", True):
        if confirm_overwrite(Desktop, kakao_pids, skip_hwnd=dialog_hwnd, timeout=6.0):
            log.debug("덮어쓰기 확인 완료")

    if not wait_file_ready(target, before, timeout=45.0):
        raise TimeoutError(f"'{target.name}' 파일이 갱신되지 않았습니다. 카카오톡 저장이 취소되었을 수 있습니다.")

    log.info("대화 저장 완료: %s", target)
    return target


def read_lines(path: Path) -> list:
    """저장된 대화 텍스트를 줄 목록으로 읽는다(인코딩 자동 판별)."""
    raw = path.read_bytes()
    text = None
    for encoding in ("utf-8-sig", "utf-8", "cp949", "utf-16"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = raw.decode("utf-8", errors="replace")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.split("\n")]
    while lines and not lines[-1].strip():
        lines.pop()
    return lines


def line_hash(line: str) -> str:
    return hashlib.sha256(line.encode("utf-8")).hexdigest()


def pick_new_lines(lines: list, room_state: dict) -> tuple:
    """지난번까지 보낸 지점 이후의 줄만 고른다. (새 줄, 상태설명)"""
    prev_count = int(room_state.get("line_count") or 0)
    prev_hash = room_state.get("last_hash") or ""

    if prev_count <= 0 or not prev_hash:
        return lines, "첫 수집"
    if prev_count == len(lines) and prev_hash == line_hash(lines[-1]):
        return [], "새 줄 없음"
    if len(lines) > prev_count and line_hash(lines[prev_count - 1]) == prev_hash:
        return lines[prev_count:], "이어서"

    # 파일 앞부분이 잘렸거나 순서가 바뀐 경우: 같은 지점을 뒤에서부터 찾아본다.
    limit = max(0, len(lines) - 2000)
    for index in range(len(lines) - 1, limit - 1, -1):
        if line_hash(lines[index]) == prev_hash:
            return lines[index + 1 :], "지점 재탐색"
    return lines, "지점을 찾지 못해 전체 재전송(서버가 중복을 걸러냅니다)"


def send_lines(cfg: dict, room: str, lines: list) -> int:
    """Worker /ingest 로 나눠 보낸다. 새로 저장된 줄 수를 돌려주고, 실패하면 예외."""
    import requests  # 여기서 import: --selftest 에서도 확인 가능

    url = normalize_worker_url(cfg["worker_url"]) + "/ingest"
    headers = {"Authorization": f"Bearer {cfg['ingest_token']}", "Content-Type": "application/json"}
    chunk = max(1, min(500, int(cfg.get("chunk_size") or 100)))
    inserted = 0

    for start in range(0, len(lines), chunk):
        part = lines[start : start + chunk]
        payload = {"room": room, "lines": part}
        last_error = None
        for attempt in range(1, 4):
            try:
                response = requests.post(url, json=payload, headers=headers, timeout=30)
                if response.status_code == 401:
                    raise RuntimeError("토큰이 맞지 않습니다(401). config.json 의 ingest_token 을 확인해 주세요.")
                if response.status_code >= 500:
                    last_error = f"서버 오류 {response.status_code}: {response.text[:200]}"
                    time.sleep(2 * attempt)
                    continue
                if response.status_code >= 400:
                    raise RuntimeError(f"요청 거부 {response.status_code}: {response.text[:300]}")
                body = response.json()
                inserted += int(body.get("inserted") or 0)
                last_error = None
                break
            except RuntimeError:
                raise
            except Exception as exc:  # noqa: BLE001  (네트워크 오류)
                last_error = str(exc)
                time.sleep(2 * attempt)
        if last_error:
            raise RuntimeError(f"{len(part)}줄 전송 실패: {last_error}")
    return inserted


def wait_until_idle(seconds: float, max_wait: float) -> bool:
    """사용자가 방금 입력했다면 잠깐 기다린다."""
    if seconds <= 0:
        return True
    started = time.time()
    while idle_seconds() < seconds:
        if time.time() - started >= max_wait:
            log.info("입력이 계속되어 %d초 기다린 뒤 그냥 진행합니다.", int(max_wait))
            return False
        time.sleep(0.5)
    return True


def room_display_name(cfg: dict, win: WinInfo, multi: bool = False) -> str:
    """서버(room)에 기록할 방 이름.

    room_name 이 비어 있으면 창 제목 그대로. 여러 방을 돌릴 때 room_name 이 정해져 있으면
    방들이 한 이름으로 섞이지 않도록 '이름 / 방제목' 으로 구분한다.
    """
    fixed = str(cfg.get("room_name") or "").strip()
    title = room_title_of(win)
    if not fixed:
        return title
    if not multi:
        return fixed
    return f"{fixed} / {title}"


def _legacy_state_keys(cfg: dict) -> list:
    """v1.0.x 는 state.json 의 키로 방 키워드를 썼다 — 업그레이드 뒤 이어서 보낼 수 있게 찾는다."""
    raw = str(cfg.get("room_title_keyword") or "").strip()
    keys: list = []
    for candidate in [raw, *parse_room_keywords(raw)]:
        if candidate and candidate not in keys:
            keys.append(candidate)
    return keys


def adopt_legacy_state(cfg: dict, state: dict, windows: list) -> int:
    """예전(키워드 키) 수집 지점을 새 키(방 제목)로 옮긴다. 옮긴 개수를 돌려준다."""
    rooms = state.setdefault("rooms", {})
    moved = 0
    for legacy in _legacy_state_keys(cfg):
        entry = rooms.get(legacy)
        if not isinstance(entry, dict):
            continue
        legacy_l = legacy.lower()
        target = None
        for win in windows:
            key = room_title_of(win)
            if not key or key in rooms:
                continue
            recorded = str(entry.get("room") or "")
            if legacy_l in (win.title or "").lower() or key.lower() == legacy_l or (recorded and recorded == key):
                target = key
                break
        if target is None:
            continue
        rooms[target] = rooms.pop(legacy)
        moved += 1
        log.info("지난 설정의 수집 지점을 '%s' 방으로 옮겼습니다(이어서 수집).", target)
    return moved


def acquire_room_state(cfg: dict, state: dict, win: WinInfo) -> tuple:
    """방별 수집 지점(state). 키는 방 제목이라 방끼리 섞이지 않는다."""
    key = room_title_of(win) or str(cfg.get("room_title_keyword") or "")
    return key, state["rooms"].setdefault(key, {})


def collect_room(cfg: dict, state: dict, win: WinInfo, multi: bool = False) -> int:
    """한 방을 저장(Ctrl+S)하고 새 줄을 보낸다. 보낸 줄 수를 돌려준다."""
    room = room_display_name(cfg, win, multi)
    file_label = room_title_of(win) if multi else ""
    _key, room_state = acquire_room_state(cfg, state, win)
    log.info("방 '%s' (창: %s) 수집 시작", room, win.title)

    wait_until_idle(float(cfg.get("idle_seconds_before_capture") or 0), float(cfg.get("idle_max_wait_seconds") or 60))

    path = export_chat(cfg, win, room_label=file_label)
    lines = read_lines(path)
    new_lines, why = pick_new_lines(lines, room_state)
    log.info("저장된 줄 %d개 · %s · 새 줄 %d개", len(lines), why, len(new_lines))

    max_lines = int(cfg.get("max_lines_per_run") or 5000)
    skipped = 0
    if len(new_lines) > max_lines:
        skipped = len(new_lines) - max_lines
        new_lines = new_lines[-max_lines:]
        log.warning("한 번에 보낼 수 있는 양(%d줄)을 넘어 오래된 %d줄은 건너뜁니다.", max_lines, skipped)

    if not new_lines:
        room_state.update(
            {
                "room": room,
                "line_count": len(lines),
                "last_run": datetime.now().isoformat(timespec="seconds"),
                "last_error": None,
            }
        )
        save_state(cfg, state)
        log.info("새로 올릴 내용이 없습니다.")
        return 0

    inserted = send_lines(cfg, room, new_lines)

    room_state.update(
        {
            "room": room,
            "line_count": len(lines),
            "last_hash": line_hash(lines[-1]) if lines else "",
            "total_sent": int(room_state.get("total_sent") or 0) + len(new_lines),
            "last_run": datetime.now().isoformat(timespec="seconds"),
            "last_error": None,
        }
    )
    save_state(cfg, state)
    log.info("전송 완료: 보낸 줄 %d개 · 새로 저장된 줄 %d개 (중복 %d개)", len(new_lines), inserted, len(new_lines) - inserted)
    if skipped:
        log.warning("이번에 건너뛴 %d줄은 다음에 다시 올라가지 않습니다(양이 많은 첫 실행에서만 생깁니다).", skipped)
    return len(new_lines)


def run_once(cfg: dict, state: dict) -> Optional[int]:
    """한 회차 수집 — 열린 방을 순서대로 돌며 새 줄을 보낸다.

    보낸 줄 수 합계를 돌려주고, 수집할 방이 없으면 None.
    한 방이 실패해도 나머지 방은 계속하며, 모든 방이 실패할 때만 예외를 올린다.
    """
    if not IS_WINDOWS:
        log.error("이 프로그램은 Windows 에서만 동작합니다.")
        return None
    if is_session_locked():
        log.info("화면이 잠겨 있어 건너뜁니다. 잠금을 풀어 주세요.")
        return None

    keyword_value = cfg.get("room_title_keyword")
    windows = find_room_windows(keyword_value)
    if not windows:
        others = [f"{w.title} [{w.process}]" for w in list_kakao_windows()]
        log.warning("수집할 카카오톡 채팅방 창을 찾지 못했습니다 — 설정: %s", describe_room_mode(keyword_value))
        if others:
            log.warning("지금 열린 카카오톡 창: %s", " / ".join(others[:8]))
        else:
            log.warning("카카오톡이 실행 중인지, 수집할 오픈채팅방 창이 열려 있는지 확인해 주세요.")
        if not collects_all_rooms(keyword_value):
            log.warning("창 제목을 확인하려면 --list-windows 로 실행해 보세요.")
        return None

    adopt_legacy_state(cfg, state, windows)

    multi = len(windows) > 1
    if multi and str(cfg.get("room_name") or "").strip():
        log.warning(
            "room_name('%s')이 정해져 있지만 방이 %d개라 '이름 / 방제목' 으로 나눠 보냅니다. "
            "방 제목 그대로 쓰려면 room_name 을 비워 두세요.",
            str(cfg.get("room_name") or "").strip(),
            len(windows),
        )

    log.info("이번 회차 수집 대상 %d개 방: %s", len(windows), " → ".join(room_title_of(w) for w in windows))

    total = 0
    failures: list = []
    for index, win in enumerate(windows, 1):
        log.info("--- [%d/%d] %s", index, len(windows), room_title_of(win))
        try:
            total += int(collect_room(cfg, state, win, multi=multi) or 0)
        except Exception as exc:  # noqa: BLE001  (한 방이 실패해도 다음 방은 계속)
            failures.append((room_title_of(win), exc))
            log.error("방 '%s' 수집 실패(다음 방으로 건너뜁니다): %s", room_title_of(win), exc)
            log.debug("%s", traceback.format_exc())
            try:
                _key, room_state = acquire_room_state(cfg, state, win)
                room_state["last_error"] = str(exc)[:300]
                room_state["last_run"] = datetime.now().isoformat(timespec="seconds")
                save_state(cfg, state)
            except Exception:  # noqa: BLE001
                pass

    if failures and len(failures) == len(windows):
        raise RuntimeError(f"모든 방({len(windows)}개) 수집에 실패했습니다: {failures[0][1]}")
    if failures:
        log.warning("%d개 방은 수집하지 못했습니다 — 다음 회차에 다시 시도합니다.", len(failures))
    return total


# --------------------------------------------------------------------------------------
# 진단
# --------------------------------------------------------------------------------------
def list_windows(config: Optional[Path] = None) -> None:
    print(f"{APP_NAME} v{VERSION} — 열려 있는 창 목록")
    if not IS_WINDOWS:
        print("Windows 에서 실행해야 창 목록을 볼 수 있습니다.")
        return
    windows = enum_windows()
    kakao = [w for w in windows if is_kakao_window(w)]
    print(f"\n[카카오톡 창] {len(kakao)}개")
    if not kakao:
        print("  (없음) 카카오톡을 실행하고 오픈채팅방 창을 열어 주세요.")
    for win in kakao:
        print(f"  - 제목: {win.title!r}  클래스: {win.class_name}  프로세스: {win.process}  최소화: {win.minimized}")

    cfg = load_config(config)
    if cfg:
        keyword_value = cfg.get("room_title_keyword")
        matched = match_room_windows(kakao, keyword_value)
        print(f"\n[수집 대상] 설정 기준 {describe_room_mode(keyword_value)} → {len(matched)}개 방")
        for index, win in enumerate(matched, 1):
            print(f"  {index}. {room_title_of(win)!r}")
        if not matched:
            print("  (없음) 수집할 방 창을 열어 두고 다시 확인해 보세요.")
    else:
        print("\n[수집 대상] 설정 파일이 아직 없습니다 — 위 제목을 보고 ③ 방 제목 키워드를 정하세요.")

    print("\n[전체 창 제목 (앞 40개)]")
    for win in windows[:40]:
        print(f"  - {win.title!r}  [{win.process or '?'}]")


def selftest() -> int:
    print(f"{APP_NAME} v{VERSION} 자체 점검")
    print(f"  실행 파일 : {sys.executable}")
    print(f"  폴더      : {data_dir()}")
    print(f"  파이썬    : {platform.python_version()} / {platform.platform()}")
    print(f"  Windows   : {IS_WINDOWS}")
    ok = True

    try:
        import pywinauto  # noqa: WPS433

        print(f"  pywinauto : {getattr(pywinauto, '__version__', 'ok')}")
    except Exception as exc:  # noqa: BLE001
        print(f"  pywinauto : 실패 — {exc}")
        ok = False

    try:
        import requests  # noqa: WPS433

        print(f"  requests  : {requests.__version__}")
    except Exception as exc:  # noqa: BLE001
        print(f"  requests  : 실패 — {exc}")
        ok = False

    if IS_WINDOWS:
        try:
            print(f"  입력 대기 : {idle_seconds():.1f}초")
            print(f"  화면 잠금 : {'잠김' if is_session_locked() else '풀림'}")
            windows = enum_windows()
            kakao = [w for w in windows if is_kakao_window(w)]
            print(f"  창 목록   : 전체 {len(windows)}개 / 카카오톡 {len(kakao)}개")
            for win in kakao[:5]:
                print(f"              - {win.title!r}")
            if not kakao:
                print("              (카카오톡이 없습니다 — 정상. 수집하려면 카카오톡이 켜져 있어야 합니다)")
        except Exception as exc:  # noqa: BLE001
            print(f"  Windows API 실패 — {exc}")
            ok = False

    cfg = load_config()
    if cfg:
        print(f"  설정 파일 : {config_path()}")
        print(f"  Worker    : {cfg.get('worker_url') or '(비어 있음)'}")
        print(f"  방 키워드 : {cfg.get('room_title_keyword') or '(비어 있음)'}  →  {describe_room_mode(cfg.get('room_title_keyword'))}")
        problems = validate_config(cfg)
        if problems:
            print("  설정 문제 : " + ", ".join(problems))
    else:
        print(f"  설정 파일 : 아직 없음 ({config_path()}) — 처음 실행하면 만들어집니다")

    print("\n결과:", "정상" if ok else "문제 있음")
    return 0 if ok else 1


def test_worker(cfg: dict) -> int:
    import requests

    base = normalize_worker_url(cfg.get("worker_url") or "")
    headers = {"Authorization": f"Bearer {cfg.get('ingest_token') or ''}"}
    ok = True
    for path in ("/health", "/stats"):
        try:
            response = requests.get(base + path, headers=headers, timeout=20)
            print(f"  GET {path} → {response.status_code} {response.text[:200]}")
            if response.status_code >= 400:
                ok = False
        except Exception as exc:  # noqa: BLE001
            print(f"  GET {path} → 실패: {exc}")
            ok = False
    return 0 if ok else 1


# --------------------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------------------
def next_run_text(minutes: float) -> str:
    return (datetime.now() + timedelta(minutes=minutes)).strftime("%H:%M")


def main(argv: Optional[list] = None) -> int:
    # 콘솔 인코딩(cp949·cp1252 등)에서 표현 못 하는 글자 때문에 멈추지 않게 — argparse 보다 먼저
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:  # noqa: BLE001
            pass

    parser = argparse.ArgumentParser(description="오픈카톡 자동 수집기 (PC 에이전트)")
    parser.add_argument("--once", action="store_true", help="한 번만 수집하고 종료")
    parser.add_argument("--setup", action="store_true", help="설정(config.json)을 새로 만들기")
    parser.add_argument("--list-windows", action="store_true", help="열려 있는 카카오톡 창 제목 보기")
    parser.add_argument("--selftest", action="store_true", help="설치 환경 점검")
    parser.add_argument("--test-worker", action="store_true", help="Worker 연결 점검")
    parser.add_argument("--config", default="", help="다른 설정 파일 경로")
    parser.add_argument("--verbose", action="store_true", help="자세한 로그")
    args = parser.parse_args(argv)

    setup_logging(args.verbose)

    if args.list_windows:
        list_windows(Path(args.config).resolve() if args.config else None)
        return 0
    if args.selftest:
        return selftest()

    cfg_path = Path(args.config).resolve() if args.config else config_path()
    cfg = load_config(cfg_path)

    if args.test_worker:
        if not cfg:
            print("설정 파일이 없습니다. 먼저 실행해 설정을 만들어 주세요.")
            return 2
        return test_worker(cfg)

    if args.setup or cfg is None:
        try:
            cfg = interactive_setup(cfg)
        except KeyboardInterrupt:
            print("\n취소했습니다.")
            return 1
        if data_dir() != app_dir():
            log.warning("exe 폴더에 쓸 수 없어 설정을 %s 에 저장했습니다.", data_dir())

    problems = validate_config(cfg)
    if problems:
        log.error("설정을 확인해 주세요: %s", ", ".join(problems))
        log.error("다시 만들려면 --setup 으로 실행하세요.")
        return 2

    state = load_state(cfg)
    interval = max(1, int(cfg.get("interval_minutes") or 10))

    log.info("=" * 60)
    log.info("%s v%s 시작 — 주기 %d분, 수집 범위 %s", APP_NAME, VERSION, interval, describe_room_mode(cfg.get("room_title_keyword")))
    log.info("Worker: %s", normalize_worker_url(cfg.get("worker_url") or ""))
    log.info("로그 파일: %s", data_dir() / "collector.log")
    log.info("=" * 60)

    if args.once:
        try:
            run_once(cfg, state)
            return 0
        except Exception:  # noqa: BLE001
            log.error("수집 실패:\n%s", traceback.format_exc())
            return 1

    while True:
        try:
            run_once(cfg, state)
        except KeyboardInterrupt:
            log.info("사용자가 멈췄습니다. 종료합니다.")
            return 0
        except Exception as exc:  # noqa: BLE001
            log.error("수집 중 문제가 생겼습니다: %s", exc)
            log.debug("%s", traceback.format_exc())
        log.info("다음 수집: %s (약 %d분 뒤) — 창을 닫지 마세요.", next_run_text(interval), interval)
        try:
            time.sleep(interval * 60)
        except KeyboardInterrupt:
            log.info("사용자가 멈췄습니다. 종료합니다.")
            return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)

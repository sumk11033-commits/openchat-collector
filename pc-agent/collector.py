#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
오픈카톡 수집기 — PC(Windows) 에이전트  v1.2.9
==================================================

카카오톡 PC 창에서 지정한 오픈채팅방을 찾아  Ctrl+S  ("대화 내용 저장")로 대화를 텍스트로
저장하고, 지난번에 보낸 지점 이후에 새로 생긴 줄만 Cloudflare Worker(/ingest)로 보냅니다.

카카오톡 자체 팝업(EVA_Window_Dblclk) 닫기 (v1.2.9)
--------------------------------------------------
  · 모니터 사진에서 `[폴더열기 | 확인]` 완료 팝업이 2개 떠 있는데도 닫히지 않았고,
    그 팝업이 포커스를 쥔 채 남아 모든 방이
    `지금 포커스를 잡고 있는 창: 클래스 EVA_Window_Dblclk [KakaoTalk.exe]` 로 실패했습니다.
  · 원인: 카카오톡은 이 팝업을 창 안에 **직접 그려서 자식 컨트롤 글자가 비어 있습니다.**
    v1.2.8 까지는 `확인`/`OK` 버튼 글자가 보여야만 팝업으로 인식했습니다.
  · 이제 자식 글자가 없어도 아래를 **모두** 만족하면 그 팝업으로 보고 닫습니다.
      카카오톡 창 · 메인 창(친구목록) 제목 아님 · `저장`/`덮어쓰` 글자 없음 ·
      글자 입력칸(RichEdit/Edit) 없음(채팅방 아님) · 지금 열려 있는 채팅방 창 아님 ·
      보이는 창(너비 120·높이 80 이상 — 0x0 트레이·숨김 보조창 제외) · 그리고
      (제목 없는 EVA_Window_Dblclk 이 포커스를 쥐었거나, 너비 520·높이 360 이하의 작은 창).
  · 닫기 순서에 **창 오른쪽 아래([확인] 자리) 클릭** 을 더했습니다 — 커서는 움직이지 않고
    그 창에만 마우스 메시지를 넣습니다.
  · 포커스가 실패할 때마다 **포커스를 쥔 카카오톡 팝업이면 그 창을 닫고** 다시 시도합니다.

5,000줄 제한 해제 · 과거 글 자동 백필 (v1.2.7)
----------------------------------------------
  · v1.2.6 이하엔 방마다 **한 회차에 5,000줄**까지만 보내고 넘는 오래된 줄을 버리는
    기본 한도가 있었습니다(`max_lines_per_run: 5000`). 그래서 `로켓그로스 로켓배송 정보공유`
    처럼 긴 방은 **오래된 17,892줄이 영영 올라가지 않았습니다.**
  · 이제 기본이 **무제한(`0`)** 입니다 — 저장된 대화를 자르지 않고 전부 보냅니다.
    `/ingest` 는 `chunk_size: 100`씩 나춰 보내므로 22,892줄도 100줄씩 순서대로 전송됩니다.
  · 기존 PC 의 `config.json`(config_version 2)을 읽으면 5,000 한도를 **자동으로 0** 으로 올리고,
    `state.json` 의 방별 커서를 **1회** 비뤄 다음 회차에 그 방의 대화를 처음부터 다시 보냅니다
    (이미 있는 줄은 Worker 가 `skipped_existing` 으로 D1 에 쓰지 않습니다).

'이미 있습니다 — 바꾸시겠습니까?' 확인 창 없애기 (v1.2.6)
----------------------------------------------------
  · 같은 이름의 `.txt` 가 남아 있으면 Windows 저장 대화상자가
    `"…파일이(가) 이미 있습니다. 바꾸시겠습니까? [예(Y)] [아니요(N)]"` 를 띄우고,
    이 창이 뜬 채로 수집이 멈춥니다(다음 방까지 전부 실패).
  · 이제 저장 버튼을 누르기 전에 **예전 파일을 `…txt.prev` 로 옆으로 치워**
    그 확인 창 자체가 뜨지 않게 합니다. 저장이 끝나면 `.prev` 는 지우고,
    저장이 실패하면 **예전 파일을 되돌려** 둡니다.
  · 그래도 창이 뜨면(파일을 치우지 못한 경우) `예(Y)` 를 자동으로 누릅니다 —
    버튼 클릭 → `Alt+Y` → `Enter` 순서.

은근한 중복 재전송 줄이기 (v1.2.5)
----------------------------------
  · 지난번에 보낸 지점(마지막 줄)을 파일의 **앞부분 어디까지도** 다시 찾아봅니다.
    (v1.2.4 이하: 마지막 2000줄만 뒤졌음) 카카오톡 대화가 아주 많은 방에서 저장 창이
    앞으로 밀리면 지점을 못 찾고 **매 회차 대화 전체를 다시 올려** 버렸고, 이것이
    Cloudflare D1 의 '하루 쓰기 10만 행' 한도를 넘게 만드는 원인이었습니다.
  · Worker(v1.1.0)도 이미 저장된 줄은 D1 에 쓰지 않고, 뒤에 붙은 새 줄만 저장합니다.
  · 개인 방(`오정연(충일 97)` 같은 1:1 · '나와의 채팅')은 config.json 의
    `exclude_room_keywords` 로 빼둘 수 있습니다. 목록(`["오정연"]`)으로 써도 됩니다.

대화 내보내기 완료 팝업 자동 닫기 (v1.2.4)
------------------------------------------
  · 카카오톡은 대화를 저장한 뒤  `대화 내보내기` (`100% 완료되었습니다.` `[폴더열기]` `[확인]`)
    팝업을 띄웁니다. 이 팝업이 뜬 채로 남아 있으면 카카오톡이 다른 방 창으로 포커스를
    넘겨주지 않아 다음 방부터 모두 실패했습니다.
  · 이제 수집 회차를 시작할 때·방 창에 포커스를 줄 때(실패하면 다시)·저장이 끝난 직후에
    `dismiss_kakao_export_popups()` 가 그 팝업을 찾아 `[확인]` 클릭 → `WM_CLOSE` → `Enter` → `Esc`
    순서로 닫습니다. 하나도 통하지 않아도 수집은 그대로 계속합니다.
  · 방 창(채팅방)·카카오톡 메인 창·저장 대화상자·덮어쓰기 확인창은 절대 건드리지 않습니다.
  · 여러 방을 돌릴 때 '나와의 채팅'(내 이름방) 같은 방을 빼려면 config.json 의
    `exclude_room_keywords` 에 그 이름을 적어 두세요. (예: "김지훈")

한글 사용자 폴더 대응 (v1.2.3)
------------------------------
  · 교체 배치(update_collector.bat)가 `C:\Users\김지훈\Downloads\...` 같은 한글 경로에서
    실패하던 문제를 고쳤습니다.
    - 배치 안에서  cd /d "%~dp0"  로 작업 폴더를 먼저 고정하고,
      대상 exe 와 새 파일이 같은 폴더에 있으면 그 폴더의 **파일명만** 씁니다(경로 자체를 안 씀).
    - `chcp 65001` 을 빼고, 배치 파일을 Windows 로캘 인코딩(cp949/mbcs)으로 씁니다.
      cmd.exe 는 배치를 콘솔 코드페이지로 읽기 때문입니다.
    - 폴더가 서로 다르면 전체 경로를 쓰되 같은 로캘 인코딩으로 씁니다.
    - 로캘 코드페이지에 없는 글자가 경로에 있으면(영문 Windows 등) 그때만 UTF-8 + chcp 65001 로
      대신 씁니다.

자동 업데이트 (v1.2.0 → v1.2.3)
------------------------------
  · 실행 파일(.exe)로 돌 때만, 시작할 때와 **수집 사이 대기 중 1분마다**(기본)
    GitHub Releases 의 'pc-latest' 릴리스에 올라온 OpenChatCollector.exe 를 확인합니다.
    (30분을 통째로 자지 않고 60초마다 깨어 확인하므로 새 버전이 올라오면 기다리지 않고 바뀝니다.)
  · 릴리스 응답의 ETag 를 저장해 If-None-Match 로 물어봅니다. 바뀐 것이 없으면 304 로 돌아오고,
    이때는 GitHub 요청 한도(익명 60회/시간)를 쓰지 않아 1분마다 확인해도 한도가 남습니다.
    (304 는 DEBUG 로그로만 남겨 콘솔을 깔끔하게 둡니다.)
  · 지금 실행 중인 exe 의 SHA-256 과 릴리스 자산의 digest(sha256:…)를 비교해 다를 때만
    새 파일을 내려받고, 크기·sha256 을 다시 검증한 뒤에만 교체합니다.
  · 교체는 update_collector.bat 이 맡습니다(ping 대기 → move /y → 새 exe 실행 → bat 자기 삭제).
  · 네트워크 오류·속도 제한(403)·인증 실패(404)는 경고만 남기고 수집을 그대로 계속합니다.
  · config.json 의 auto_update 를 false 로 두면 확인하지 않습니다.
    저장소가 비공개라면 github_token(Contents: Read-only)을 넣어야 업데이트를 읽을 수 있습니다.

대기 중 콘솔 명령 (v1.2.2)
-------------------------
  · 콘솔에  u  또는  restart  (r · update 도 됨) 를 치고 엔터를 누르면
    다음 수집까지 기다리지 않고 곧바로 업데이트를 확인합니다.
  · 새 버전이 있으면 내려받아 검증한 뒤 교체·재시작하고, 이미 최신이면 그 자리에서 한 번 더 수집합니다.
  · 입력은 데몬 스레드가 읽으므로 대기가 막히지 않고, 콘솔이 없는 곳(백그라운드·테스트)에서는 조용히 무시됩니다.

하루 저장 한도 (v1.2.8)
----------------------
  · Cloudflare D1 무료 요금제는 계정 전체에서 하루 10만 행까지만 쓸 수 있습니다(한국 시각 오전 9시에 초기화).
    옛 대화를 한꺼번에 올리면 이 한도를 넘겨 같은 계정의 다른 서비스까지 저장이 막힙니다.
  · 그래서 하루에 서버에 새로 저장하는 줄을 max_new_lines_per_day(기본 1만 줄)까지만 보냅니다.
    오래된 줄부터 보내고, 한도에 닿으면 보낸 데까지만 기록해 두었다가 다음 날 이어서 보냅니다.
  · 한도를 다 쓴 날은 저장(Ctrl+S)도 하지 않고 쉽니다. 서버(Worker v1.2.0)가 하루 상한(429)으로
    답해도 같은 방식으로 멈춥니다.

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
  OpenChatCollector.exe --check-update   새 버전이 있는지만 확인 (내려받지 않음)
  OpenChatCollector.exe --update-now     지금 확인하고 새 버전이 있으면 바로 교체·재시작
  OpenChatCollector.exe --verbose        자세한 로그

  실행 중에는 콘솔에  u  또는  restart  를 치고 엔터를 누르면 바로 업데이트를 확인합니다.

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
import locale
import logging
import logging.handlers
import os
import platform
import queue
import re
import subprocess
import sys
import threading
import time
import traceback
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

APP_NAME = "OpenChatCollector"
VERSION = "1.2.9"
IS_WINDOWS = os.name == "nt"

# 창 상태·포커스 관련 상수 (Windows 가 아니어도 이름은 있어야 테스트·검증이 쉽다)
SW_SHOW = 5
SW_RESTORE = 9
GA_ROOT = 2
VK_MENU = 0x12  # Alt 키 — 포커스 잠금(ForegroundLockTimeout)을 푸는 데 쓴다
VK_RETURN = 0x0D
VK_ESCAPE = 0x1B
KEYEVENTF_KEYUP = 0x0002

# 창 메시지 상수 — 카카오톡 완료 팝업을 마우스 없이 닫는 데 쓴다(v1.2.4)
WM_CLOSE = 0x0010
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
BM_CLICK = 0x00F5
#: 직접 그린 팝업의 [확인] 자리를 누를 때 쓰는 마우스 메시지 (v1.2.9)
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
MK_LBUTTON = 0x0001
# 대화상자 표준 버튼 ID — '다른 이름으로 저장 확인'의 '예'는 ID 6 이다(v1.2.6)
DLG_IDYES = 6

# 카카오톡 메인 창 제목(방 창과 구분하기 위해 제외)
KAKAO_MAIN_TITLES = {"카카오톡", "kakaotalk", "kakaotalk pc", "친구", "채팅"}

DEFAULT_CONFIG = {
    "worker_url": "",
    "ingest_token": "",
    "room_title_keyword": "",
    "room_name": "",
    #: 이 글자가 들어간 방 창은 건너뛴다 (예: "김지훈" = 나와의 채팅). 비우면 쓰지 않는다.
    "exclude_room_keywords": "",
    "interval_minutes": 10,
    "idle_seconds_before_capture": 5,
    "idle_max_wait_seconds": 60,
    "export_dir": "./exports",
    "chunk_size": 100,
    #: 한 회차에 보낼 최대 줄 수. 0 이하이면 무제한 — 저장된 대화를 자르지 않고 전부 보낸다.
    #: v1.2.7 부터 기본이 무제한(0)이다(옛 기본값 5000 은 오래된 줄을 건너뛰었다).
    "max_lines_per_run": 0,
    #: 하루(UTC, 한국 시각 오전 9시에 바뀜)에 서버에 새로 저장할 최대 줄 수 (v1.2.8).
    #: 옛 대화를 한꺼번에 올리다 Cloudflare D1 하루 쓰기 한도(계정 전체 10만 행)를 넘기지 않도록
    #: 나눠 보낸다. 다 쓰면 그날은 수집을 쉬고, 다음 날 이어서 보낸다. 0 이하이면 무제한.
    "max_new_lines_per_day": 10000,
    "save_dialog_timeout_seconds": 25,
    "overwrite_confirm": True,
    "state_file": "./state.json",
    # --- 자동 업데이트 (v1.2.0, 대기 중 1분 확인은 v1.2.2) ---
    "auto_update": True,
    #: 0 이면 매 회차 확인. v1.2.2 부터는 대기 중에도 60초마다 깨어 이 간격으로 확인한다.
    "update_check_minutes": 1,
    "update_repo": "sumk11033-commits/openchat-collector",
    "github_token": "",
    "update_check_url": "",
    #: 설정 파일 세대 — 옛 파일의 기본값을 새 기본값으로 올리고, 한 번 백필하는 데 쓴다
    "config_version": 3,
}

#: 이번 설정 세대(v1.2.7). 옛 config.json 은 읽을 때 한 번 올려 준다.
CONFIG_VERSION = 3
#: v1.2.1 이하가 설정 파일에 적어 두던 확인 간격(분) — 새 기본값과 같으면 올린다
LEGACY_UPDATE_CHECK_MINUTES = 30
#: v1.2.6 이하가 한 회차 업로드 한도로 쓰던 값(줄). 이 값이 남아 있으면 무제한(0)으로 올린다.
LEGACY_MAX_LINES_PER_RUN = 5000
#: 무제한을 뜻하는 값 — 자르지 않고 저장된 대화 전체를 보낸다.
MAX_LINES_UNLIMITED = 0
#: 하루 새 줄 기본 한도(v1.2.8) — Worker 의 하루 쓰기 상한(4만 행 ≈ 1만 줄)과 맞춘다.
DAILY_NEW_LINES_DEFAULT = 10000
#: state.json 에 적는 오늘(UTC) 전송 기록 키
DAILY_STATE_KEY = "daily"
#: 설정을 읽을 때만 쓰는 내부 표시(config.json 에는 쓰지 않는다).
#: v1.2.7: 옛 세대 설정을 읽었다 → state.json 커서를 1회 비워 백필한다.
BACKFILL_PENDING_KEY = "_backfill_pending"
#: state.json 에 적어 두는 백필 완료 세대 — 두 번 다시 비우지 않게 한다.
BACKFILL_STATE_KEY = "backfill_version"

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
    if not isinstance(raw, dict):
        log.error("config.json 형식이 예상과 다릅니다: %s", path)
        return None
    cfg = dict(DEFAULT_CONFIG)
    cfg.update({k: v for k, v in raw.items() if v is not None})
    # 손으로 고친 config.json 의 worker_url 끝에 '/' 가 남아 있어도 /ingest 가 깨지지 않게
    cfg["worker_url"] = normalize_worker_url(str(cfg.get("worker_url") or ""))
    # 키워드를 목록으로 적은 경우(`["오정연"]`)도 문자열 목록으로 받아 준다(v1.2.5)
    for key in ("room_title_keyword", "exclude_room_keywords"):
        if isinstance(cfg.get(key), (list, tuple, set)):
            cfg[key] = ",".join(str(item) for item in cfg[key] if item is not None)
    return apply_config_migrations(cfg, raw)


def apply_config_migrations(cfg: dict, raw: Optional[dict] = None) -> dict:
    """옛 config.json 을 새 기본값에 맞춰 올린다(v1.2.2 → v1.2.7).

    - v1.2.1 이하 config.json 에는 update_check_minutes: 30 이 적혀 있다.
      그대로 두면 대기 중 1분마다 확인하는 새 기능이 30분에 한 번만 돌기 때문에,
      config_version 이 없는 옛 파일이면서 값이 옛 기본값(30) 그대로일 때만 1분으로 올린다.
      (그 밖의 값은 사용자가 고른 것으로 보고 건드리지 않는다.)
    - v1.2.7: 옛 세대(config_version < 3) 파일에 남아 있는 5,000줄 한도를 무제한(0)으로 올리고,
      이 PC 의 state.json 커서를 1회 비워 제한 때문에 건너뛴 옛 글까지 다시 올리게 표시한다.
    """
    raw = raw if isinstance(raw, dict) else {}
    version = parse_config_version(raw.get("config_version"))
    if not raw.get("config_version"):
        try:
            minutes = int(cfg.get("update_check_minutes"))
        except (TypeError, ValueError):
            minutes = UPDATE_CHECK_MINUTES_DEFAULT
        if minutes == LEGACY_UPDATE_CHECK_MINUTES:
            cfg["update_check_minutes"] = UPDATE_CHECK_MINUTES_DEFAULT
            log.info(
                "config.json 의 update_check_minutes 를 %d분 → %d분으로 올렸습니다(v1.2.2: 대기 중 1분마다 새 버전 확인).",
                LEGACY_UPDATE_CHECK_MINUTES,
                UPDATE_CHECK_MINUTES_DEFAULT,
            )
    if version < CONFIG_VERSION:
        limit = max_lines_setting(cfg.get("max_lines_per_run"))
        if limit == LEGACY_MAX_LINES_PER_RUN:
            cfg["max_lines_per_run"] = MAX_LINES_UNLIMITED
            log.info(
                "config.json 의 max_lines_per_run 을 %d줄 → 무제한(0)으로 올렸습니다(v1.2.7: 5,000줄 제한 해제).",
                LEGACY_MAX_LINES_PER_RUN,
            )
        if limit == MAX_LINES_UNLIMITED or limit == LEGACY_MAX_LINES_PER_RUN:
            # 한도에 걸려 건너뛴 옛 글을 다시 올리도록 이번 한 번만 커서를 비운다.
            cfg[BACKFILL_PENDING_KEY] = True
    cfg["config_version"] = CONFIG_VERSION
    return cfg


def parse_config_version(value) -> int:
    """config_version 을 숫자로 읽는다. 없거나 엉뚱하면 0(가장 옛 세대)."""
    if isinstance(value, bool) or value is None:
        return 0
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return 0


def max_lines_setting(value) -> int:
    """max_lines_per_run 을 '실제로 자를 줄 수'로 읽는다. 0 이하·빈 값·잘못된 값은 0(무제한).

    v1.2.6 까지는 `int(cfg.get("max_lines_per_run") or 5000)` 이라 0 을 넣어도 5000 으로
    덮어썼다. v1.2.7 부터는 0 을 '무제한'으로 그대로 받는다.
    """
    if isinstance(value, bool) or value is None:
        return MAX_LINES_UNLIMITED
    try:
        number = int(float(str(value).strip()))
    except (TypeError, ValueError):
        return MAX_LINES_UNLIMITED
    return number if number > 0 else MAX_LINES_UNLIMITED


def daily_lines_setting(value) -> int:
    """max_new_lines_per_day 를 숫자로 읽는다. 0 이하는 무제한(0), 빈 값·잘못된 값은 기본 1만 줄."""
    if isinstance(value, bool) or value is None or str(value).strip() == "":
        return DAILY_NEW_LINES_DEFAULT
    try:
        number = int(float(str(value).strip()))
    except (TypeError, ValueError):
        return DAILY_NEW_LINES_DEFAULT
    return number if number > 0 else 0


def public_config(cfg: dict) -> dict:
    """config.json 에 쓰지 않는 내부 표시(_로 시작하는 키)를 뺀 설정."""
    return {k: v for k, v in cfg.items() if not str(k).startswith("_")}


def save_config(cfg: dict, path: Optional[Path] = None) -> Path:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(public_config(cfg), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def normalize_worker_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if url and not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    return url


def as_bool(value, default: bool = False) -> bool:
    """config.json 의 True/False 는 물론 "false"·"0"·"off" 같은 글자도 뜻대로 읽는다."""
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("", "none", "null"):
        return default  # 비어 있으면 정한 기본값을 쓴다
    if text in ("1", "true", "yes", "y", "on", "ok"):
        return True
    if text in ("0", "false", "no", "n", "off"):
        return False
    return default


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
    print(" ⑦ 은 새 버전 자동 업데이트에만 씁니다. 저장소가 비공개라 토큰이 있어야 확인됩니다.")
    print("    GitHub → Settings → Developer settings → Personal access tokens → Fine-grained tokens")
    print("    → 이 저장소만 선택 → Contents: Read-only → 생성한 토큰을 붙여 넣으세요. (모르면 엔터)")
    existing_token = str(base.get("github_token") or "").strip()
    # 토큰은 화면에 다시 보여 주지 않는다(기본값으로 노출 금지). 엔터면 지금 값을 그대로 둔다.
    token_prompt = (
        "⑦ GitHub 토큰 (엔터 = 지금 값 그대로, 새로 바꿀 때만 입력)"
        if existing_token
        else "⑦ GitHub 토큰 (자동 업데이트용, 없으면 엔터)"
    )
    github_token = _ask(token_prompt, "").strip() or existing_token

    cfg = dict(base)
    cfg.update(
        {
            "worker_url": url,
            "ingest_token": token.strip(),
            "room_title_keyword": keyword.strip(),
            "room_name": room_name.strip(),
            "interval_minutes": interval,
            "export_dir": export_dir,
            "github_token": github_token,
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


def reset_room_cursors(state: dict) -> int:
    """모든 방의 '마지막 지점'(line_count·last_hash)을 지운다. 지운 방 수를 돌려준다.

    지점이 없으면 pick_new_lines 가 그 방의 저장된 대화 전체를 '첫 수집'으로 본다.
    이미 서버에 있는 줄은 Worker v1.1.0 이 skipped_existing 으로 걸러 D1 쓰기를 하지 않는다.
    """
    rooms = state.get("rooms")
    if not isinstance(rooms, dict):
        return 0
    touched = 0
    for entry in rooms.values():
        if not isinstance(entry, dict):
            continue
        if entry.get("line_count") or entry.get("last_hash"):
            entry["line_count"] = 0
            entry["last_hash"] = ""
            touched += 1
    return touched


def utc_today() -> str:
    """D1 하루 한도가 바뀌는 기준 날짜(UTC). 한국 시각으로는 오전 9시에 바뀐다."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def daily_entry(state: dict) -> dict:
    """오늘(UTC) 전송 기록. 날짜가 바뀌면 새로 시작한다."""
    today = utc_today()
    entry = state.get(DAILY_STATE_KEY)
    if not isinstance(entry, dict) or entry.get("day") != today:
        entry = {"day": today, "inserted": 0, "blocked": ""}
        state[DAILY_STATE_KEY] = entry
    return entry


def daily_remaining(cfg: dict, state: dict) -> Optional[int]:
    """오늘 더 저장할 수 있는 새 줄 수. 무제한이면 None, 오늘 멈춤 상태면 0."""
    entry = daily_entry(state)
    if entry.get("blocked"):
        return 0
    limit = daily_lines_setting(cfg.get("max_new_lines_per_day"))
    if not limit:
        return None
    return max(0, limit - int(entry.get("inserted") or 0))


def apply_startup_migrations(cfg: dict, path: Optional[Path] = None) -> bool:
    """v1.2.7 1회 백필 — 5,000줄 제한으로 건너뛴 옛 글까지 자동으로 다시 올린다.

    옛 세대(config_version < 3) config.json 을 읽었다는 표시가 있으면
    state.json 의 방별 커서를 한 번만 비우고, config.json 을 새 세대(3)로 저장한다.
    state.json 에 backfill_version 이 이미 적혀 있으면 다시 비우지 않는다(중복 백필 방지).
    돌려주는 값: 이번에 커서를 비웠으면 True.
    """
    if not cfg.get(BACKFILL_PENDING_KEY):
        return False
    state = load_state(cfg)
    if parse_config_version(state.get(BACKFILL_STATE_KEY)) >= CONFIG_VERSION:
        cfg.pop(BACKFILL_PENDING_KEY, None)
        return False
    rooms = reset_room_cursors(state)
    state[BACKFILL_STATE_KEY] = CONFIG_VERSION
    save_state(cfg, state)
    save_config(cfg, path)
    cfg.pop(BACKFILL_PENDING_KEY, None)
    log.info(
        "v1.2.7: 5,000줄 제한을 없앴습니다 — 방 %d곳의 수집 지점을 비워 다음 회차에 저장된 대화를 "
        "처음부터 다시 보냅니다(서버가 이미 있는 줄은 건너뜁니다).",
        rooms,
    )
    return True


#: Win32 RECT — 창 크기(GetWindowRect/GetClientRect)를 읽는 데 쓴다.
#: Windows 가 아니어도 구조 정의는 있어야 한다(같은 크기의 구조체면 된다).
class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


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
    # SwitchToThisWindow(HWND hwnd, BOOL fUnknown) — SetForegroundWindow 가 막힐 때의 보조 수단
    user32.SwitchToThisWindow.argtypes = [wintypes.HWND, wintypes.BOOL]
    user32.SwitchToThisWindow.restype = None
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
    # 자식 컨트롤(버튼 글자) 읽기 — '대화 내보내기' 완료 팝업 알아보기 (v1.2.4)
    CHILDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumChildWindows.argtypes = [wintypes.HWND, CHILDENUMPROC, wintypes.LPARAM]
    user32.EnumChildWindows.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = [wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    user32.OpenInputDesktop.restype = wintypes.HANDLE
    user32.CloseDesktop.argtypes = [wintypes.HANDLE]
    user32.CloseDesktop.restype = wintypes.BOOL
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    # 창 크기 — 자식 글자가 없는 카카오톡 자체 팝업을 작은 대화상자로 알아보는 데 쓴다 (v1.2.9)
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
    user32.GetClientRect.restype = wintypes.BOOL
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


def enum_windows(include_untitled: bool = False) -> list:
    """보이는 최상위 창 목록.

    include_untitled=True 면 제목이 없는 창(카카오톡의 제목 없는 EVA_Window_Dblclk 같은 팝업)도
    포함한다(v1.2.4 — '대화 내보내기' 완료 팝업 찾기).
    """
    if not IS_WINDOWS:
        return []
    found = []

    def callback(hwnd, lparam):  # noqa: ARG001
        try:
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0 and not include_untitled:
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
    config.json 에 목록으로 적어도(`["오정연", "나와의 채팅"]`) 같은 결과가 나온다(v1.2.5).
    """
    if isinstance(value, (list, tuple, set)):
        value = ",".join(str(item) for item in value if item is not None)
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


def describe_exclude(exclude_value) -> str:
    """제외 목록 설명 (비어 있으면 빈 문자열)."""
    keywords = parse_room_keywords(exclude_value)
    return " + ".join(f"'{k}'" for k in keywords)


def is_excluded_room(title: str, exclude_value) -> bool:
    """방 창 제목이 제외 목록(exclude_room_keywords)에 걸리는지 (v1.2.4).

    '나와의 채팅'은 제목이 내 프로필 이름이라 다른 방법으로는 알아볼 수 없어,
    config.json 의 exclude_room_keywords 에 그 이름을 적으면 건너뛴다.
    """
    keywords = parse_room_keywords(exclude_value)
    if not keywords:
        return False
    text = (title or "").lower()
    return any(keyword.lower() in text for keyword in keywords)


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


def match_room_windows(windows: list, keyword_value, exclude_value="") -> list:
    """키워드에 맞는 카카오톡 채팅방 창을 중복 없이, 키워드 순서대로 모은다.

    - 키워드가 비었거나 '*' 이면 열린 채팅방 전부(제목 순으로 같은 순서가 나오게 정렬)
    - 키워드가 여러 개면 적은 순서대로, 키워드마다 제목이 정확히 같은 창을 먼저
    - 한 창이 두 키워드에 걸려도 한 번만(1번방 → 2번방 → …)
    - exclude_value 에 걸리는 제목의 창은 빼 준다(v1.2.4: '나와의 채팅' 등)
    """
    rooms = [
        win
        for win in windows
        if is_chat_room_window(win) and not is_excluded_room(win.title, exclude_value)
    ]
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


def find_room_windows(keyword_value=None, exclude_value="") -> list:
    """지금 열려 있는 창 중에서 수집할 방들을 고른다."""
    return match_room_windows(enum_windows(), keyword_value, exclude_value)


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


def release_alt_menu() -> bool:
    """Alt 로 켜진 메뉴 모드를 한 번 더 눌러(누름·뗌) 되돌린다.

    포커스 잠금을 풀려고 Alt 를 눌렀다 떼면 그 창의 메뉴 모드가 켜질 수 있다.
    같은 방법으로 한 번 더 누르면 메뉴 모드가 꺼지고, 마지막 입력도 계속 우리 프로세스라
    SetForegroundWindow 는 그대로 허용된다.
    """
    return tap_alt_key()


def switch_to_window(hwnd: int) -> bool:
    """SwitchToThisWindow(hwnd, True) — SetForegroundWindow 가 막힐 때의 보조 수단.

    창의 최상위 핸들(hwnd)을 직접 지정하므로, 프로세스의 다른 최상위 창이 아니라
    수집할 방 창이 앞으로 올라온다.
    """
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        user32.SwitchToThisWindow(hwnd, True)
        return True
    except Exception as exc:  # noqa: BLE001  (아주 오래된 Windows·가짜 API 대비)
        log.debug("SwitchToThisWindow 실패(0x%x): %s", hwnd, exc)
        return False


def bring_to_front(hwnd: int, settle: float = 0.0) -> bool:
    """대상 창의 스레드에 붙어 BringWindowToTop + SetForegroundWindow 를 한 번 시도한다."""
    if not IS_WINDOWS or not hwnd:
        return False
    foreground = user32.GetForegroundWindow()
    current_tid = kernel32.GetCurrentThreadId()
    attached = []
    try:
        for target in (foreground, hwnd):
            tid = user32.GetWindowThreadProcessId(target, None) if target else 0
            if tid and tid != current_tid:
                if user32.AttachThreadInput(current_tid, tid, True):
                    attached.append(tid)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    except Exception as exc:  # noqa: BLE001
        log.debug("창을 앞으로 올리지 못했습니다(0x%x): %s", hwnd, exc)
    finally:
        for tid in attached:
            try:
                user32.AttachThreadInput(current_tid, tid, False)
            except Exception:  # noqa: BLE001
                pass
    if settle:
        time.sleep(settle)
    return is_foreground_window(hwnd)


def pywinauto_set_focus(hwnd: int) -> bool:
    """폴백: pywinauto 로 대상 창(hwnd)을 직접 잡아 포커스를 준다(focus_window 가 1회만 부른다).

    `app.top_window()` 는 프로세스의 다른 최상위 창(제목 없는 EVA_Window_Dblclk 같은 창)을
    잡아 엉뚱한 창에 포커스를 준다. 반드시 `app.window(handle=hwnd)` 로 그 창을 지정한다.
    """
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        try:
            from pywinauto import Application  # noqa: WPS433
        except Exception:  # noqa: BLE001
            from pywinauto.application import Application  # noqa: WPS433
        app = Application(backend="win32").connect(handle=hwnd)
        app.window(handle=hwnd).set_focus()
        return True
    except Exception as exc:  # noqa: BLE001
        log.debug("pywinauto set_focus 폴백 실패: %s", exc)
        return False


def focus_window(hwnd: int, settle: float = 0.6, attempts: int = 3) -> bool:
    """창을 앞으로 꺼내 포커스를 준다. 안 되면 몇 번 다시 시도하고, 마지막에 pywinauto 로 1회 더."""
    if not IS_WINDOWS:
        return False
    if is_foreground_window(hwnd):
        # 이미 이 창이 포커스를 잡고 있으면 키 입력·창 전환을 하지 않는다.
        log.debug("이미 포커스를 잡고 있는 창입니다(0x%x) — 그대로 씁니다.", hwnd)
        return True
    # v1.2.4: '대화 내보내기' 완료 팝업이 떠 있으면 카카오톡이 포커스를 넘기지 않는다.
    #         먼저 그 팝업을 닫고(방 창은 건드리지 않는다) 다시 확인한다.
    if dismiss_kakao_export_popups() and is_foreground_window(hwnd):
        return True
    for attempt in range(1, attempts + 1):
        if _focus_once(hwnd, settle):
            return True
        log.debug("창 포커스 %d/%d회 실패 — 다시 시도", attempt, attempts)
        # 실패했다면 팝업이 새로 떴거나 미처 못 닫은 것일 수 있다 — 한 번 더 정리한다.
        dismiss_kakao_export_popups(attempts=1)
        # v1.2.9: 포커스를 쥐고 있는 창이 카카오톡 자체 팝업(EVA_Window_Dblclk, 자식 글자 없음)이면
        #         그 창을 닫고 다시 시도한다. 채팅방·메인 창이면 그대로 둔다.
        if close_foreground_kakao_popup():
            log.debug("포커스를 쥔 카카오톡 팝업을 닫았습니다 — 방 창을 다시 올려 봅니다.")
        time.sleep(0.4)

    if pywinauto_set_focus(hwnd):
        time.sleep(settle)
        if is_foreground_window(hwnd):
            log.debug("pywinauto set_focus 로 포커스를 잡았습니다.")
            return True
    log.debug("창 포커스를 잡지 못했습니다(0x%x).", hwnd)
    return False


def _focus_once(hwnd: int, settle: float = 0.6) -> bool:
    """창을 한 번 앞으로 꺼내 본다.

    1) 이미 이 창이 포커스를 잡고 있으면 아무 키도 누르지 않고 바로 성공
    2) 최소화면 SW_RESTORE, 아니면 SW_SHOW 로 보이게
    3) 스레드를 붙여 BringWindowToTop + SetForegroundWindow (키 입력 없이)
    4) 안 되면 SwitchToThisWindow(hwnd, True)
    5) 그래도 안 되면 그때만 Alt 키로 포커스 잠금(ForegroundLockTimeout)을 풀고 3~4를 다시
       (Alt 로 켜진 메뉴 모드는 한 번 더 눌러 되돌린다)
    """
    if not IS_WINDOWS or not hwnd:
        return False
    if is_foreground_window(hwnd):
        log.debug("이미 포커스를 잡고 있는 창입니다(0x%x) — 키 입력 없이 넘어갑니다.", hwnd)
        return True
    try:
        # 1) 최소화면 되살리고, 아니면 보이기만 한다.
        user32.ShowWindow(hwnd, SW_RESTORE if user32.IsIconic(hwnd) else SW_SHOW)
    except Exception as exc:  # noqa: BLE001
        log.debug("ShowWindow 실패: %s", exc)
    time.sleep(0.25)
    if is_foreground_window(hwnd):
        return True

    # 2) 키 입력 없이: 스레드를 붙여 BringWindowToTop + SetForegroundWindow
    if bring_to_front(hwnd, settle):
        return True

    # 3) SwitchToThisWindow — SetForegroundWindow 가 막혔을 때 창 핸들로 직접 올린다.
    switch_to_window(hwnd)
    if settle:
        time.sleep(settle)
    if is_foreground_window(hwnd):
        return True

    # 4) 1차 SetForegroundWindow 가 안 먹혔을 때만 Alt 키로 포커스 잠금을 푼다.
    if not tap_alt_key():
        return False
    release_alt_menu()  # Alt 로 켜진 메뉴 모드가 남지 않게 되돌린다.
    if bring_to_front(hwnd, settle):
        return True
    switch_to_window(hwnd)
    if settle:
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
        if title:
            label = f"'{title}'"
        else:
            # 제목이 없으면 클래스명만으로는 어느 창인지 알기 어려우므로 핸들도 같이 보여 준다.
            label = f"클래스 {info.class_name} (0x{int(info.hwnd or hwnd):x})"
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
    """`…파일이(가) 이미 있습니다. 바꾸시겠습니까?` → 예 (v1.2.6에서 한 단계 보강).

    v1.2.6 부터는 저장 전에 예전 파일을 옆으로 치우므로(`stash_existing_export`)
    이 창은 보통 뜨지 않는다. 그래도 뜨는 경우(파일을 치우지 못했거나 카카오톡이 늦게
    물어보는 경우)를 위해 남겨 둔다. 누르는 순서:
      ① 창의 표준 '예' 버튼(ID 6)을 BM_CLICK — 마우스를 움직이지 않는다
      ② 버튼 글자로 찾아 클릭 (`예(Y)` `예(&Y)` `Yes`)
      ③ Alt+Y, 그것도 안 되면 Enter
    """
    _, send_keys = _load_pywinauto()
    deadline = time.time() + timeout
    while time.time() < deadline:
        for win in _visible_dialogs(Desktop, exclude_hwnd=skip_hwnd):
            try:
                pid = int(win.element_info.process_id or 0)
                texts = [win.window_text() or ""]
                try:
                    texts += [child.window_text() or "" for child in win.children()]
                except Exception:  # noqa: BLE001
                    pass
                blob = " ".join(texts)
                lowered = blob.lower()
                strong = (
                    "바꾸시겠" in blob
                    or "덮어쓰" in blob
                    or "already exists" in lowered
                    or "replace" in lowered
                )
                weak = ("이미" in blob and "있습니다" in blob) or "이(가)" in blob or "(가)" in blob
                if not (strong or weak):
                    continue
                # 다른 프로그램의 확인 창을 잘못 누르지 않도록: 약한 단서는 카카오톡 창일 때만
                if not strong and kakao_pids and pid not in kakao_pids:
                    continue
                log.info("덮어쓰기 확인 창을 찾았습니다: %s", blob.strip()[:80])
                # ① 표준 '예' 버튼(ID 6)
                try:
                    button = user32.GetDlgItem(int(win.element_info.handle), DLG_IDYES)
                    if button:
                        user32.SendMessageW(button, BM_CLICK, 0, 0)
                        time.sleep(0.3)
                        return True
                except Exception as exc:  # noqa: BLE001
                    log.debug("덮어쓰기 '예' 버튼 BM_CLICK 실패: %s", exc)
                # ② 버튼 글자로 찾기
                for spec in (
                    {"title_re": "^(예|&?Yes|응)", "class_name": "Button"},
                    {"title": "예(&Y)", "class_name": "Button"},
                    {"title": "예(Y)", "class_name": "Button"},
                    {"title": "&Yes", "class_name": "Button"},
                    {"title": "Yes", "class_name": "Button"},
                ):
                    try:
                        button = win.child_window(**spec)
                        if button.exists(timeout=0.3):
                            button.click_input()
                            time.sleep(0.3)
                            return True
                    except Exception:  # noqa: BLE001
                        continue
                # ③ Alt+Y (단추 글자의 밑줄 문자) → Enter
                try:
                    win.set_focus()
                    send_keys("%y")
                    time.sleep(0.3)
                    return True
                except Exception:  # noqa: BLE001
                    send_keys("{ENTER}")
                    return True
            except Exception:  # noqa: BLE001
                continue
        time.sleep(0.2)
    return False


# --------------------------------------------------------------------------------------
# '대화 내보내기' 완료 팝업 자동 닫기 (v1.2.4)
# --------------------------------------------------------------------------------------
#: 카카오톡이 대화를 저장한 뒤 띄우는 팝업 제목 (화면에는 '대화 내보내기')
EXPORT_POPUP_TITLES = ("대화 내보내기", "내보내기")
#: 제목 없이 뜨거나 '알림' 으로 뜨는 같은 팝업을 알아볼 때 함께 보는 글자
EXPORT_POPUP_BODY_KEYS = ("완료되었습니다", "내보내기", "폴더열기")
#: 제목 없이 뜨는 알림 창의 제목 후보
KAKAO_ALERT_TITLES = {"알림", "카카오톡 알림", "안내", "카카오톡"}
#: 팝업에서 누르는 확인 버튼 글자 (& 없는 것으로 비교)
CONFIRM_BUTTON_TEXTS = {"확인", "확인(o)", "확인(y)", "ok", "close", "닫기"}
#: 이런 글이 있는 창은 닫지 않는다 — 진행 중인 내보내기를 취소하거나 저장을 망칠 수 있다.
POPUP_CANCEL_TEXTS = {"취소", "아니오", "아니요", "no", "cancel", "cancle"}
#: 글자 입력칸 클래스 — 이것이 있으면 채팅방 창이다(절대 닫지 않는다)
TEXT_INPUT_CLASSES = ("edit", "richedit", "richedit20a", "richedit20w", "richedit50w")
#: 카카오톡이 직접 그리는(자식 컨트롤 글자가 빈) 팝업의 창 클래스 (v1.2.9)
KAKAO_POPUP_CLASS = "eva_window_dblclk"
#: 자식 글자가 없는 창을 '작은 대화상자' 로 볼 최대 크기(픽셀). 이보다 크면 채팅방·메인 창이다.
POPUP_MAX_WIDTH = 520
POPUP_MAX_HEIGHT = 360
#: 0x0 트레이·숨김 보조창은 닫지 않는다 — 이보다 작으면 팝업이 아니다 (v1.2.9)
POPUP_MIN_WIDTH = 120
POPUP_MIN_HEIGHT = 80


@dataclass
class KakaoPopup:
    """닫아야 할 카카오톡 팝업 하나."""

    win: WinInfo
    #: 'export' = 대화 내보내기 완료 · 'alert' = 제목 없는 완료 알림 ·
    #: 'popup' = 자식 글자가 없는 카카오톡 자체 팝업(EVA_Window_Dblclk, v1.2.9)
    kind: str = "export"
    controls: tuple = ()  # ((클래스, 글자, hwnd), ...)
    confirm_hwnd: int = 0

    @property
    def hwnd(self) -> int:
        return int(self.win.hwnd or 0)

    @property
    def title(self) -> str:
        return (self.win.title or "").strip()


def _control_pairs(controls) -> list:
    """(클래스, 글자, hwnd) 목록으로 정리한다(글자만 온 경우도 받아 준다)."""
    out = []
    for item in controls or ():
        if isinstance(item, (tuple, list)):
            cls = str(item[0] or "") if len(item) > 0 else ""
            text = str(item[1] or "") if len(item) > 1 else ""
            hwnd = int(item[2] or 0) if len(item) > 2 else 0
        else:
            cls, text, hwnd = "", str(item or ""), 0
        out.append((cls, text, hwnd))
    return out


def _normalized(text: str) -> str:
    """버튼 글자 비교용: 앞뒤 공백·&·끝의 단축키 괄호를 걷어낸 소문자."""
    value = (text or "").strip().lower().replace("&", "")
    return re.sub(r"\s*\([a-z]\)$", "", value).strip()


def is_window_visible(hwnd: int) -> bool:
    """창이 화면에 보이는지 — 0x0 트레이·숨김 보조창을 걸러낸다(v1.2.9)."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        return bool(user32.IsWindowVisible(hwnd))
    except Exception as exc:  # noqa: BLE001
        log.debug("창 표시 여부를 읽지 못했습니다(0x%x): %s", int(hwnd or 0), exc)
        return False


def window_rect(hwnd: int) -> Optional[tuple]:
    """창 바깥 크기 (너비, 높이) 픽셀. 읽지 못하면 None (v1.2.9)."""
    if not IS_WINDOWS or not hwnd:
        return None
    try:
        rect = RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        return (int(rect.right - rect.left), int(rect.bottom - rect.top))
    except Exception as exc:  # noqa: BLE001
        log.debug("창 크기를 읽지 못했습니다(0x%x): %s", int(hwnd or 0), exc)
        return None


def window_client_size(hwnd: int) -> Optional[tuple]:
    """창 안쪽(클라이언트) 크기 (너비, 높이) 픽셀 — 마우스 메시지 좌표는 이 기준이다(v1.2.9)."""
    if not IS_WINDOWS or not hwnd:
        return None
    try:
        rect = RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
            return None
        return (int(rect.right - rect.left), int(rect.bottom - rect.top))
    except Exception as exc:  # noqa: BLE001
        log.debug("창 안쪽 크기를 읽지 못했습니다(0x%x): %s", int(hwnd or 0), exc)
        return None


def foreground_window_handle() -> int:
    """지금 포커스를 잡고 있는 최상위 창 hwnd (없으면 0)."""
    if not IS_WINDOWS:
        return 0
    try:
        return int(user32.GetForegroundWindow() or 0)
    except Exception:  # noqa: BLE001
        return 0


def open_chat_window_hwnds(windows=None) -> set:
    """지금 열려 있는 카카오톡 채팅방 창 hwnd — 팝업으로 오인해 닫으면 안 되는 창(v1.2.9)."""
    try:
        if windows is None:
            windows = enum_windows()
    except Exception as exc:  # noqa: BLE001
        log.debug("채팅방 창 목록을 읽지 못했습니다: %s", exc)
        return set()
    found = set()
    for win in windows or ():
        if not is_chat_room_window(win):
            continue
        title = (win.title or "").strip()
        # 제목이 '대화 내보내기'/'알림' 인 창은 채팅방이 아니라 팝업이다.
        if title.lower() in KAKAO_ALERT_TITLES or any(title.startswith(key) for key in EXPORT_POPUP_TITLES):
            continue
        found.add(int(win.hwnd or 0))
    return found


def looks_like_custom_popup(win: WinInfo, pairs=(), title: Optional[str] = None, chat_hwnds=None) -> bool:
    """자식 컨트롤 글자가 비어 있는 카카오톡 자체 팝업(닫아도 되는 창)인지 (v1.2.9).

    카카오톡은 `[폴더열기 | 확인]` 완료 팝업을 EVA_Window_Dblclk 창 안에 **직접 그리는**
    경우가 있어, 자식 컨트롤에 `확인` 글자가 없다. 그런 팝업이 포커스를 쥐고 있으면
    다른 방 창으로 포커스가 넘어가지 않아 모든 방 수집이 실패한다.

    잘못된 창을 닫지 않도록 아래를 **모두** 만족해야 True 다.
      · 카카오톡 창이고, 메인 창(친구목록) 제목이 아니고, `저장` 글자가 없다
      · 글자 입력칸(RichEdit/Edit)이 없다 — 채팅방 창 제외
      · 지금 열려 있는 채팅방 창(chat_hwnds)이 아니다 — 수집 대상은 절대 닫지 않는다
      · 보이는 창이고 너무 작지 않다(0x0 트레이·숨김 보조창 제외)
      · (제목 없는 EVA_Window_Dblclk 이 지금 포커스를 쥐었거나)
        또는 (너비 520·높이 360 이하의 작은 대화상자 모양)
    """
    try:
        if not is_kakao_window(win):
            return False
        text = (win.title or "").strip() if title is None else str(title or "").strip()
        if text.lower() in KAKAO_MAIN_TITLES:
            return False
        if "저장" in text:
            return False  # '대화 내용 저장' 대화상자
        hwnd = int(win.hwnd or 0)
        if not hwnd:
            return False
        body = " ".join(str(item[1] or "") for item in _control_pairs(pairs))
        if "덮어쓰" in body or "파일 이름" in body:
            return False
        if chat_hwnds is None:
            chat_hwnds = open_chat_window_hwnds()
        if hwnd in set(chat_hwnds or ()):
            return False
        if not is_window_visible(hwnd):
            return False
        size = window_rect(hwnd)
        if not size:
            return False  # 크기를 모르면 닫지 않는다(안전 우선)
        width, height = size
        if width < POPUP_MIN_WIDTH or height < POPUP_MIN_HEIGHT:
            return False  # 0x0·너무 작은 보조창
        untitled = not text
        if (
            untitled
            and (win.class_name or "").strip().lower() == KAKAO_POPUP_CLASS
            and hwnd == foreground_window_handle()
        ):
            return True  # 제목 없는 EVA_Window_Dblclk 이 포커스를 쥐고 있다 — 실제로 막고 있던 창
        return width <= POPUP_MAX_WIDTH and height <= POPUP_MAX_HEIGHT
    except Exception as exc:  # noqa: BLE001  (팝업 판단이 수집을 막으면 안 된다)
        log.debug("커스텀 팝업 판단 중 오류(무시): %s", exc)
        return False


def looks_like_export_popup(win: WinInfo, controls=(), chat_hwnds=None) -> str:
    """이 창이 '대화 내보내기' 완료 팝업인지 판단한다.

    돌려주는 값: 'export'(대화 내보내기 완료) · 'alert'(제목 없이 뜬 같은 알림) ·
    'popup'(자식 글자가 없는 카카오톡 자체 팝업, v1.2.9) · ''(아님).
    방 창(채팅방)·메인 창·저장 대화상자·덮어쓰기 확인·취소할 수 있는 창은 절대 고르지 않는다.
    """
    try:
        if not is_kakao_window(win):
            return ""
        title = (win.title or "").strip()
        if title.lower() in KAKAO_MAIN_TITLES:
            return ""
        pairs = _control_pairs(controls)
        classes = " ".join(cls.lower() for cls, _text, _hwnd in pairs)
        texts = [text.strip() for _cls, text, _hwnd in pairs if (text or "").strip()]
        body = " ".join(texts)
        if any(marker in classes for marker in TEXT_INPUT_CLASSES):
            return ""  # 글자 입력칸이 있으면 채팅방 창이다
        if "저장" in title:
            return ""  # '대화 내용 저장' 대화상자
        if "덮어쓰" in body or "파일 이름" in body:
            return ""  # 덮어쓰기 확인·저장 대화상자의 자식 창
        normalized = [_normalized(text) for text in texts]
        if any(text in POPUP_CANCEL_TEXTS for text in normalized):
            return ""  # 취소할 수 있는 창 = 진행 중인 내보내기·다른 확인창
        has_confirm = any(text in CONFIRM_BUTTON_TEXTS for text in normalized)
        finished = ("완료" in body) or ("폴더열기" in body) or ("완료" in title)
        if title in EXPORT_POPUP_TITLES:
            # 제목이 정확히 '대화 내보내기'/'내보내기' — 카카오톡의 완료 팝업
            return "export"
        if any(title.startswith(key) for key in EXPORT_POPUP_TITLES):
            # 제목에 방 이름이 붙는 버전: 버튼·완료 글이 함께 있어야 믿는다
            return "export" if (has_confirm or finished) else ""
        if has_confirm and (not title or title in KAKAO_ALERT_TITLES):
            if any(key in body for key in EXPORT_POPUP_BODY_KEYS):
                return "export" if "내보내기" in body else "alert"
        # v1.2.9: 카카오톡이 직접 그려 자식 글자가 비어 있는 팝업(EVA_Window_Dblclk).
        #         v1.2.8 까지는 `확인` 버튼 글자가 있어야만 팝업으로 알아봐서 닫지 못했고,
        #         그 팝업이 포커스를 쥔 채 남아 모든 방이 실패했다.
        if looks_like_custom_popup(win, pairs=pairs, title=title, chat_hwnds=chat_hwnds):
            return "popup"
        return ""
    except Exception as exc:  # noqa: BLE001  (팝업 판단이 수집을 막으면 안 된다)
        log.debug("팝업 판단 중 오류(무시): %s", exc)
        return ""


def find_confirm_button(controls) -> int:
    """팝업 안의 '확인' 버튼 hwnd (없으면 0)."""
    for _cls, text, hwnd in _control_pairs(controls):
        if _normalized(text) in CONFIRM_BUTTON_TEXTS and hwnd:
            return int(hwnd)
    return 0


def enum_child_controls(hwnd: int) -> list:
    """창의 자식 컨트롤 [(클래스, 글자, hwnd)] — 버튼 글자를 읽어 팝업을 알아본다."""
    if not IS_WINDOWS or not hwnd:
        return []
    found = []

    def callback(child, lparam):  # noqa: ARG001
        try:
            length = user32.GetWindowTextLengthW(child)
            text = ""
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(child, buf, length + 1)
                text = buf.value
            class_buf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(child, class_buf, 256)
            found.append((class_buf.value, text, int(child)))
        except Exception:  # noqa: BLE001
            pass
        return True

    try:
        user32.EnumChildWindows(hwnd, CHILDENUMPROC(callback), 0)
    except Exception as exc:  # noqa: BLE001
        log.debug("창(0x%x)의 자식 컨트롤을 읽지 못했습니다: %s", hwnd, exc)
        return []
    return found


def find_export_popups(windows=None, controls_of=None) -> list:
    """지금 떠 있는 '대화 내보내기' 완료 팝업 목록.

    windows 를 주지 않으면 제목 없는 창까지 포함해 카카오톡 창을 훑는다.
    """
    if not IS_WINDOWS:
        return []
    controls_of = controls_of or enum_child_controls
    try:
        if windows is None:
            windows = [w for w in enum_windows(include_untitled=True) if is_kakao_window(w)]
    except Exception as exc:  # noqa: BLE001
        log.debug("팝업을 찾으려고 창 목록을 읽지 못했습니다: %s", exc)
        return []

    popups = []
    chat_hwnds = open_chat_window_hwnds(windows)
    for win in windows or ():
        try:
            controls = controls_of(win.hwnd)
            kind = looks_like_export_popup(win, controls, chat_hwnds=chat_hwnds)
            if not kind:
                continue
            popups.append(
                KakaoPopup(
                    win=win,
                    kind=kind,
                    controls=tuple(_control_pairs(controls)),
                    confirm_hwnd=find_confirm_button(controls),
                )
            )
        except Exception as exc:  # noqa: BLE001
            log.debug("창(0x%x)이 완료 팝업인지 보지 못했습니다: %s", int(win.hwnd or 0), exc)
            continue
    return popups


def is_window_alive(hwnd: int) -> bool:
    """창이 아직 살아 있는지."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        return bool(user32.IsWindow(hwnd))
    except Exception:  # noqa: BLE001
        return False


def wait_window_gone(hwnd: int, timeout: float = 0.8) -> bool:
    """창이 사라질 때까지 짧게 기다린다."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not is_window_alive(hwnd):
            return True
        time.sleep(0.05)
    return not is_window_alive(hwnd)


def click_confirm_button(popup: KakaoPopup) -> bool:
    """'확인' 버튼을 마우스 움직임 없이 누른다(BM_CLICK)."""
    hwnd = int(popup.confirm_hwnd or find_confirm_button(popup.controls) or 0)
    if not hwnd:
        return False
    try:
        user32.SendMessageW(hwnd, BM_CLICK, 0, 0)
        return True
    except Exception as exc:  # noqa: BLE001
        log.debug("확인 버튼 클릭 실패: %s", exc)
        return False


def post_key_to_window(hwnd: int, vk: int) -> bool:
    """그 창에만 키 입력 메시지를 넣는다 — 다른 프로그램으로 새지 않는다."""
    if not hwnd:
        return False
    try:
        user32.PostMessageW(hwnd, WM_KEYDOWN, vk, 0)
        user32.PostMessageW(hwnd, WM_KEYUP, vk, 0)
        return True
    except Exception as exc:  # noqa: BLE001
        log.debug("키 메시지 전송 실패(0x%x): %s", hwnd, exc)
        return False


def post_close_message(hwnd: int) -> bool:
    """WM_CLOSE 로 그 창만 닫는다."""
    if not hwnd:
        return False
    try:
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        return True
    except Exception as exc:  # noqa: BLE001
        log.debug("WM_CLOSE 전송 실패(0x%x): %s", hwnd, exc)
        return False


def press_key_on_popup(popup: KakaoPopup, key: str = "enter") -> bool:
    """팝업에 포커스가 확실히 왔을 때만 Enter/Esc 를 보낸다(다른 창에 키가 새지 않게)."""
    hwnd = popup.hwnd
    if not hwnd or not IS_WINDOWS:
        return False
    try:
        user32.SetForegroundWindow(hwnd)
    except Exception as exc:  # noqa: BLE001
        log.debug("팝업 포커스 실패(0x%x): %s", hwnd, exc)
    time.sleep(0.2)
    if not is_foreground_window(hwnd):
        log.debug("팝업에 포커스를 주지 못해 키 입력은 건너뜁니다(0x%x).", hwnd)
        return False
    _Desktop, send_keys = _load_pywinauto()
    if send_keys is None:
        return False
    try:
        send_keys("{ENTER}" if str(key).lower() == "enter" else "{ESC}")
        return True
    except Exception as exc:  # noqa: BLE001
        log.debug("팝업 키 입력 실패: %s", exc)
        return False


def click_popup_confirm_area(popup: KakaoPopup) -> bool:
    """팝업 오른쪽 아래([확인] 자리)를 창 메시지로 눌러 본다 (v1.2.9).

    카카오톡이 직접 그린 팝업은 버튼이 자식 컨트롤이 아니라 그림이라 `BM_CLICK` 을 쓸 수 없다.
    커서를 움직이지 않도록 그 창에만 `WM_LBUTTONDOWN/UP` 을 넣는다.
    카카오톡 팝업에서 가장 오른쪽 아래 버튼은 `[확인]` 이다(왼쪽은 `[폴더열기]`).
    """
    hwnd = popup.hwnd
    if not hwnd or not IS_WINDOWS:
        return False
    size = window_client_size(hwnd) or window_rect(hwnd)
    if not size:
        return False
    width, height = int(size[0]), int(size[1])
    if width <= 0 or height <= 0:
        return False
    x = max(width - 40, 5)
    y = max(height - 20, 5)
    point = (y << 16) | (x & 0xFFFF)
    try:
        user32.PostMessageW(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, point)
        time.sleep(0.05)
        user32.PostMessageW(hwnd, WM_LBUTTONUP, 0, point)
        return True
    except Exception as exc:  # noqa: BLE001
        log.debug("팝업 확인 자리 클릭 실패(0x%x): %s", hwnd, exc)
        return False


def close_kakao_popup(popup: KakaoPopup, timeout: float = 0.8) -> str:
    """팝업 하나를 닫는다. 성공한 방법을 돌려주고, 끝까지 못 닫으면 ''."""
    if not popup or not popup.hwnd:
        return ""
    if not is_window_alive(popup.hwnd):
        return "이미 닫힘"
    if click_confirm_button(popup) and wait_window_gone(popup.hwnd, timeout):
        return "확인 버튼"
    if post_close_message(popup.hwnd) and wait_window_gone(popup.hwnd, timeout):
        return "WM_CLOSE"
    # v1.2.9: 자식 글자가 없는 자체 팝업 — 오른쪽 아래 [확인] 자리를 눌러 본다.
    if popup.kind == "popup" and click_popup_confirm_area(popup) and wait_window_gone(popup.hwnd, timeout):
        return "확인 영역 클릭"
    if post_key_to_window(popup.hwnd, VK_RETURN) and wait_window_gone(popup.hwnd, timeout):
        return "Enter(메시지)"
    if press_key_on_popup(popup, "enter") and wait_window_gone(popup.hwnd, timeout):
        return "Enter"
    if press_key_on_popup(popup, "esc") and wait_window_gone(popup.hwnd, timeout):
        return "Esc"
    return ""


def dismiss_kakao_export_popups(attempts: int = 2, finder=None, closer=None) -> int:
    """카카오톡 '대화 내보내기' 완료 팝업을 닫는다. 닫은 개수를 돌려주며 예외를 올리지 않는다.

    수집 회차 시작·방 창 포커스 직전/실패 뒤·저장 직후에 부른다. 하나도 못 닫아도
    수집은 그대로 계속한다(팝업이 사라지면 다음 시도에서 성공한다).
    """
    if not IS_WINDOWS:
        return 0
    finder = finder or find_export_popups
    closer = closer or close_kakao_popup
    closed = 0
    leftover = []
    try:
        for _attempt in range(max(1, int(attempts))):
            popups = finder()
            if not popups:
                return closed
            leftover = []
            for popup in popups:
                method = closer(popup)
                label = popup.title or "(제목 없음)"
                if method:
                    closed += 1
                    log.info("카카오톡 '%s' 완료 팝업을 닫았습니다(%s).", label, method)
                else:
                    leftover.append(label)
            if not leftover:
                return closed
        if leftover:
            log.warning(
                "카카오톡 '%s' 팝업을 닫지 못했습니다 — 다음 번에 다시 닫아 봅니다(수집은 계속합니다).",
                ", ".join(leftover),
            )
    except Exception as exc:  # noqa: BLE001  (팝업 정리가 수집을 막으면 안 된다)
        log.debug("완료 팝업 정리 중 오류(무시하고 계속): %s", exc)
    return closed


def foreground_kakao_popup() -> "Optional[KakaoPopup]":
    """지금 포커스를 잡고 있는 창이 닫아도 되는 카카오톡 팝업이면 그것 (v1.2.9)."""
    if not IS_WINDOWS:
        return None
    hwnd = foreground_window_handle()
    if not hwnd:
        return None
    info = window_info(hwnd)
    if info is None:
        return None
    controls = enum_child_controls(hwnd)
    kind = looks_like_export_popup(info, controls)
    if not kind:
        return None
    return KakaoPopup(
        win=info,
        kind=kind,
        controls=tuple(_control_pairs(controls)),
        confirm_hwnd=find_confirm_button(controls),
    )


def close_foreground_kakao_popup(timeout: float = 0.8) -> str:
    """포커스를 쥐고 있는 카카오톡 팝업을 닫는다 — 포커스 실패 안전망 (v1.2.9).

    `focus_window()` 가 방 창을 앞으로 올리지 못했을 때, 막고 있는 창이 '대화 내보내기'
    완료 팝업이거나 자식 글자가 없는 자체 팝업(EVA_Window_Dblclk)이면 그 창을 닫는다.
    채팅방·메인 창이면 아무 것도 하지 않는다. 돌려주는 값: 닫은 방법 또는 ''(팝업 아님·못 닫음).
    """
    if not IS_WINDOWS:
        return ""
    popup = foreground_kakao_popup()
    if popup is None:
        return ""
    method = close_kakao_popup(popup, timeout=timeout)
    label = popup.title or "제목 없음"
    if method:
        log.info("포커스를 잡고 있던 카카오톡 팝업(%s)을 닫았습니다(%s) — 포커스를 다시 시도합니다.", label, method)
    else:
        log.warning("포커스를 잡고 있는 카카오톡 팝업(%s)을 닫지 못했습니다.", label)
    return method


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


def stash_existing_export(target: Path) -> Optional[Path]:
    """저장 전에 같은 이름의 예전 파일을 `…txt.prev` 로 옆으로 치운다 (v1.2.6).

    Windows 의 '다른 이름으로 저장' 은 같은 이름 파일이 있으면
    `"…파일이(가) 이미 있습니다. 바꾸시겠습니까?"` 확인 창을 띄우고,
    이 창이 뜬 채로 있으면 저장이 진행되지 않아 수집이 멈춥니다.
    파일을 옆으로 치워 두면 그 창 자체가 뜨지 않습니다.
    (지웠다가 실패하면 통째로 잃으므로, 지우지 않고 이름만 바꿔 둡니다.)
    """
    if not target.exists():
        return None
    backup = target.with_name(target.name + ".prev")
    try:
        target.replace(backup)  # 같은 이름의 .prev 가 있으면 그것을 덮어쓴다
        return backup
    except OSError as exc:
        log.debug("예전 대화 파일을 옆으로 치우지 못했습니다(무시하고 계속): %s", exc)
        return None


def restore_stashed_export(backup: Optional[Path], target: Path) -> bool:
    """저장이 실패했을 때 치워 둔 예전 파일을 제자리로 돌린다 (v1.2.6)."""
    if backup is None or not backup.exists():
        return False
    try:
        backup.replace(target)
        return True
    except OSError as exc:
        log.warning("예전 대화 파일을 되돌리지 못했습니다: %s", exc)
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

    # v1.2.6: 같은 이름 파일이 있으면 Windows 가 '이미 있습니다 — 바꾸시겠습니까?' 확인 창을
    #         띄우고 저장이 거기서 멈춘다. 저장 전에 예전 파일을 옆으로 치워 창 자체를 없앤다.
    #         (지우지 않고 이름만 바꿔 두고, 저장이 끝나지 않으면 되돌린다)
    backup = stash_existing_export(target)
    if backup is not None:
        log.debug("예전 대화 파일을 %s 로 치우고 저장합니다.", backup.name)

    try:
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

        # 파일을 치우지 못했거나 카카오톡이 늦게 물어보는 경우를 대비한 안전망:
        # `…이(가) 이미 있습니다. 바꾸시겠습니까? [예(Y)]` → 예.
        if cfg.get("overwrite_confirm", True):
            if confirm_overwrite(Desktop, kakao_pids, skip_hwnd=dialog_hwnd, timeout=6.0):
                log.info("덮어쓰기 확인 창에서 '예'를 눌렀습니다.")

        if not wait_file_ready(target, before, timeout=45.0):
            raise TimeoutError(f"'{target.name}' 파일이 갱신되지 않았습니다. 카카오톡 저장이 취소되었을 수 있습니다.")
    except Exception:
        # 저장이 끝나지 않았으면 치워 둔 예전 파일을 제자리로 돌려 둔다.
        if restore_stashed_export(backup, target):
            log.warning("저장이 끝나지 않아 예전 대화 파일을 되돌렸습니다: %s", target.name)
        raise

    if backup is not None:
        try:
            backup.unlink()
        except OSError as exc:
            log.debug("치워 둔 예전 파일을 지우지 못했습니다(무시): %s", exc)

    log.info("대화 저장 완료: %s", target)
    # v1.2.4: 저장이 끝나면 '대화 내보내기 — 100% 완료되었습니다.' 팝업이 따라 뜬다.
    #         이 팝업이 남아 있으면 다음 방 창의 포커스를 막으므로 여기서 확실히 닫는다("남았으면 한 번 더").
    dismiss_kakao_export_popups(attempts=2)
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
    # v1.2.5: 마지막 2000줄만 보던 것을 파일 앞부분까지 넓혔다 — 아주 긴 방에서 저장 창이
    # 밀려 지점을 못 찾고 대화 전체를 다시 올리던 일(→ D1 쓰기 한도 초과)을 막는다.
    for index in range(len(lines) - 1, -1, -1):
        if line_hash(lines[index]) == prev_hash:
            return lines[index + 1 :], "지점 재탐색"
    return lines, "지점을 찾지 못해 전체 재전송(서버가 중복을 걸러냅니다)"


def send_lines(cfg: dict, room: str, lines: list) -> int:
    """Worker /ingest 로 나눠 보낸다. 새로 저장된 줄 수를 돌려주고, 실패하면 예외."""
    inserted, _sent, _stop = send_lines_limited(cfg, room, lines, None)
    return inserted


def _daily_cap_reply(response) -> Optional[dict]:
    """Worker v1.2.0 의 하루 쓰기 상한 응답(429 daily_write_cap)이면 본문을 돌려준다."""
    if response.status_code != 429:
        return None
    try:
        body = response.json()
    except Exception:  # noqa: BLE001
        return None
    if isinstance(body, dict) and body.get("error") == "daily_write_cap":
        return body
    return None


def send_lines_limited(cfg: dict, room: str, lines: list, budget: Optional[int]) -> tuple:
    """오래된 줄부터 나눠 보내되, 오늘 새로 저장할 줄이 budget 에 닿으면 멈춘다(v1.2.8).

    돌려주는 값: (새로 저장된 줄 수, 앞에서부터 끝까지 처리한 줄 수, 멈춘 이유 또는 "")
    - budget 이 None 이면 무제한.
    - 서버가 하루 상한(429 daily_write_cap)이나 일부만 저장(capped)으로 답하면 그 묶음은
      처리하지 않은 것으로 보고 멈춘다. 다음에 다시 보내면 이미 들어간 줄은 서버가 걸러 낸다.
    """
    import requests  # 여기서 import: --selftest 에서도 확인 가능

    url = normalize_worker_url(cfg["worker_url"]) + "/ingest"
    headers = {"Authorization": f"Bearer {cfg['ingest_token']}", "Content-Type": "application/json"}
    chunk = max(1, min(500, int(cfg.get("chunk_size") or 100)))
    inserted = 0
    start = 0

    while start < len(lines):
        size = chunk
        if budget is not None:
            remaining = budget - inserted
            if remaining <= 0:
                return inserted, start, "daily_limit"
            size = min(chunk, remaining)
        part = lines[start : start + size]
        payload = {"room": room, "lines": part}
        last_error = None
        for attempt in range(1, 4):
            try:
                response = requests.post(url, json=payload, headers=headers, timeout=30)
                if response.status_code == 401:
                    raise RuntimeError("토큰이 맞지 않습니다(401). config.json 의 ingest_token 을 확인해 주세요.")
                if _daily_cap_reply(response) is not None:
                    return inserted, start, "server_cap"
                if response.status_code >= 500:
                    last_error = f"서버 오류 {response.status_code}: {response.text[:200]}"
                    time.sleep(2 * attempt)
                    continue
                if response.status_code >= 400:
                    raise RuntimeError(f"요청 거부 {response.status_code}: {response.text[:300]}")
                body = response.json()
                inserted += int(body.get("inserted") or 0)
                if isinstance(body, dict) and body.get("capped"):
                    return inserted, start, "server_cap"
                last_error = None
                break
            except RuntimeError:
                raise
            except Exception as exc:  # noqa: BLE001  (네트워크 오류)
                last_error = str(exc)
                time.sleep(2 * attempt)
        if last_error:
            raise RuntimeError(f"{len(part)}줄 전송 실패: {last_error}")
        start += len(part)
    return inserted, start, ""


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

    # v1.2.8: 오늘 저장 한도를 다 썼으면 저장(Ctrl+S)도 하지 않고 다음 날(한국 시각 오전 9시)까지 쉰다.
    budget = daily_remaining(cfg, state)
    if budget == 0:
        log.info("오늘 저장 한도를 다 써서 방 '%s' 은 쉽니다. 한국 시각 오전 9시 이후에 이어서 보냅니다.", room)
        return 0

    log.info("방 '%s' (창: %s) 수집 시작", room, win.title)

    wait_until_idle(float(cfg.get("idle_seconds_before_capture") or 0), float(cfg.get("idle_max_wait_seconds") or 60))

    path = export_chat(cfg, win, room_label=file_label)
    lines = read_lines(path)
    new_lines, why = pick_new_lines(lines, room_state)
    log.info("저장된 줄 %d개 · %s · 새 줄 %d개", len(lines), why, len(new_lines))

    max_lines = max_lines_setting(cfg.get("max_lines_per_run"))
    skipped = 0
    if max_lines and len(new_lines) > max_lines:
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

    inserted, sent, stop = send_lines_limited(cfg, room, new_lines, budget)

    # new_lines 는 늘 lines 의 뒷부분이다 — 보낸 데까지만 지점을 옮겨, 남은 줄은 다음 날 이어서 보낸다.
    done = len(lines) - len(new_lines) + sent
    entry = daily_entry(state)
    entry["inserted"] = int(entry.get("inserted") or 0) + inserted
    if stop:
        entry["blocked"] = stop
    room_state.update(
        {
            "room": room,
            "line_count": done,
            "last_hash": line_hash(lines[done - 1]) if done > 0 else "",
            "total_sent": int(room_state.get("total_sent") or 0) + sent,
            "last_run": datetime.now().isoformat(timespec="seconds"),
            "last_error": None,
        }
    )
    save_state(cfg, state)
    if stop:
        log.warning(
            "오늘 저장 한도에 닿아 멈춥니다(%s): 보낸 줄 %d개 · 새로 저장된 줄 %d개 · 남은 %d줄은 한국 시각 오전 9시 이후에 이어서 보냅니다.",
            "서버 상한" if stop == "server_cap" else f"하루 {daily_lines_setting(cfg.get('max_new_lines_per_day'))}줄",
            sent,
            inserted,
            len(new_lines) - sent,
        )
        return sent
    log.info("전송 완료: 보낸 줄 %d개 · 새로 저장된 줄 %d개 (중복 %d개)", len(new_lines), inserted, len(new_lines) - inserted)
    if skipped:
        log.warning(
            "이번에 건너뛴 %d줄은 다음에 다시 올라가지 않습니다(직접 정한 한도). 한도 없이 보내려면 config.json 의 max_lines_per_run 을 0 으로 두세요.",
            skipped,
        )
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

    # v1.2.4: 지난 회차에서 남은 '대화 내보내기' 완료 팝업을 회차 시작 때 먼저 정리한다.
    dismiss_kakao_export_popups()

    keyword_value = cfg.get("room_title_keyword")
    exclude_value = cfg.get("exclude_room_keywords") or ""
    windows = find_room_windows(keyword_value, exclude_value)
    if exclude_value:
        skipped = [w for w in match_room_windows(enum_windows(), keyword_value) if w not in windows]
        if skipped:
            log.info(
                "제외 목록(%s)에 걸린 방 %d개는 건너뜁니다: %s",
                describe_exclude(exclude_value),
                len(skipped),
                " / ".join(room_title_of(w) for w in skipped),
            )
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
        exclude_value = cfg.get("exclude_room_keywords") or ""
        matched = match_room_windows(kakao, keyword_value, exclude_value)
        print(f"\n[수집 대상] 설정 기준 {describe_room_mode(keyword_value)} → {len(matched)}개 방")
        if exclude_value:
            print(f"  (제외: {describe_exclude(exclude_value)})")
        for index, win in enumerate(matched, 1):
            print(f"  {index}. {room_title_of(win)!r}")
        if not matched:
            print("  (없음) 수집할 방 창을 열어 두고 다시 확인해 보세요.")
    else:
        print("\n[수집 대상] 설정 파일이 아직 없습니다 — 위 제목을 보고 ③ 방 제목 키워드를 정하세요.")

    popups = find_export_popups()
    if popups:
        print(f"\n[대화 내보내기 완료 팝업] {len(popups)}개 — 수집을 돌리면 자동으로 닫힙니다.")
        for popup in popups:
            print(f"  - 제목: {popup.title or '(제목 없음)'!r}")

    print("\n[전체 창 제목 (앞 40개)]")
    for win in windows[:40]:
        print(f"  - {win.title!r}  [{win.process or '?'}]")


def selftest() -> int:
    print(f"{APP_NAME} v{VERSION} 자체 점검")
    print(f"  실행 파일 : {sys.executable}")
    print(f"  폴더      : {data_dir()}")
    print(f"  파이썬    : {platform.python_version()} / {platform.platform()}")
    print(f"  Windows   : {IS_WINDOWS}")
    print(f"  실행 형태 : {'exe (자동 업데이트 켜짐)' if is_frozen() else '스크립트 (자동 업데이트 건너뜀)'}")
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
        print(f"  자동 업데이트: {describe_update_setting(cfg)}")
        limit = max_lines_setting(cfg.get("max_lines_per_run"))
        print(f"  회차 한도 : {'무제한' if not limit else f'{limit}줄'} (max_lines_per_run={cfg.get('max_lines_per_run')})")
        daily = daily_lines_setting(cfg.get("max_new_lines_per_day"))
        print(f"  하루 한도 : {'무제한' if not daily else f'새 줄 {daily}줄'} (max_new_lines_per_day={cfg.get('max_new_lines_per_day')})")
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
# 자동 업데이트 (v1.2.0)
# --------------------------------------------------------------------------------------
# GitHub App 에 workflows 권한이 없어 워크플로는 그대로 두고, 이미 올라가 있는
# 'pc-latest' 릴리스(OpenChatCollector.exe)를 Releases API 로 확인한다.
#   API   https://api.github.com/repos/<repo>/releases/tags/pc-latest
#   자산  OpenChatCollector.exe  (digest = "sha256:...")
# 저장소가 비공개면 토큰이 있어야 읽을 수 있으므로 config.json 의 github_token 을 쓴다.
# --------------------------------------------------------------------------------------
UPDATE_TAG = "pc-latest"
DEFAULT_UPDATE_REPO = "sumk11033-commits/openchat-collector"
UPDATE_ASSET_NAME = "OpenChatCollector.exe"
UPDATE_API_TEMPLATE = "https://api.github.com/repos/{repo}/releases/tags/{tag}"
UPDATE_BATCH_NAME = "update_collector.bat"
#: 로캘 코드페이지로 배치를 쓸 수 없을 때만 쓰는 대체 줄(UTF-8 배치)
UPDATE_BATCH_CHCP_UTF8 = "chcp 65001 >nul"
UPDATE_NEW_SUFFIX = ".new"
UPDATE_OLD_SUFFIX = ".old"
#: digest 가 없는 응답에서 '시각'으로 판단할 때의 여유(초) — 저장·복사 시각 오차를 넘긴다.
UPDATE_TIME_TOLERANCE = 90.0
#: 자동 확인이 너무 자주 돌지 않게 하는 최소 간격(분). 0 이면 회차마다 확인.
UPDATE_CHECK_MINUTES_DEFAULT = 1
#: 릴리스 응답의 ETag 와 지난 릴리스 정보를 두는 파일(설정 폴더).
UPDATE_CACHE_NAME = "update_etag.json"

#: 마지막으로 확인한 시각(모노토닉 아님 — 테스트·로그용 값)
_last_update_check = 0.0


class UpdateError(RuntimeError):
    """업데이트 확인·다운로드 실패. kind 로 원인을 구분한다.

    kind: network(연결 실패) · auth(토큰/비공개 접근) · not_found(릴리스·자산 없음)
          · rate_limit(속도 제한) · http(그 밖의 오류 응답) · verify(검증 불일치) · platform
    """

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


def is_frozen() -> bool:
    """PyInstaller 로 만든 exe 로 돌고 있는지(자동 업데이트는 exe 일 때만)."""
    return bool(getattr(sys, "frozen", False))


def format_size(num_bytes) -> str:
    try:
        value = float(num_bytes)
    except (TypeError, ValueError):
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def parse_digest(value) -> str:
    """'sha256:ab…' · 'sha256=ab…' · 맨 hex 를 64자 소문자 hex 로. 아니면 빈 값."""
    text = str(value or "").strip().lower()
    if "=" in text and ":" not in text:
        text = text.split("=", 1)[1].strip()
    if text.startswith("sha256:"):
        text = text.split(":", 1)[1].strip()
    return text if re.fullmatch(r"[0-9a-f]{64}", text) else ""


def parse_iso_time(value) -> float:
    """'2026-12-12T11:38:24Z' → epoch 초. 못 읽으면 0.0."""
    text = str(value or "").strip()
    if not text:
        return 0.0
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return 0.0


def file_sha256(path, chunk_size: int = 1024 * 1024) -> str:
    """파일의 SHA-256 (16MB exe 도 1MB씩 읽어 메모리를 아낀다)."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(chunk_size), b""):
            digest.update(block)
    return digest.hexdigest()


def local_file_info(path) -> dict:
    """실행 중인 exe 의 sha256·크기·수정시각."""
    target = Path(path)
    stat = target.stat()
    return {
        "path": str(target),
        "sha256": file_sha256(target),
        "size": int(stat.st_size),
        "mtime": float(stat.st_mtime),
    }


def github_token(cfg: dict) -> str:
    """업데이트 확인용 토큰 — config.json 의 github_token, 없으면 환경변수 OPENCHAT_GITHUB_TOKEN."""
    token = str(cfg.get("github_token") or "").strip()
    if token:
        return token
    return str(os.environ.get("OPENCHAT_GITHUB_TOKEN") or "").strip()


def github_headers(cfg: dict, accept: str = "application/vnd.github+json") -> dict:
    headers = {
        "Accept": accept,
        "User-Agent": f"{APP_NAME}/{VERSION}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = github_token(cfg)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def update_api_url(cfg: dict) -> str:
    """릴리스 정보를 읽을 주소. update_check_url 로 다른 주소를 쓸 수도 있다."""
    custom = str(cfg.get("update_check_url") or "").strip()
    if custom:
        return custom
    repo = str(cfg.get("update_repo") or DEFAULT_UPDATE_REPO).strip().strip("/")
    return UPDATE_API_TEMPLATE.format(repo=repo, tag=UPDATE_TAG)


def pick_exe_asset(assets, name: str = UPDATE_ASSET_NAME):
    """릴리스 자산 목록에서 받을 exe 를 고른다(assets[0] 은 config.example.json 일 수 있다)."""
    items = [asset for asset in (assets or []) if isinstance(asset, dict)]
    wanted = name.lower()
    for asset in items:
        if str(asset.get("name") or "").strip().lower() == wanted:
            return asset
    exes = [asset for asset in items if str(asset.get("name") or "").lower().endswith(".exe")]
    return exes[0] if len(exes) == 1 else None


def response_header(response, name: str, default: str = "") -> str:
    """응답 헤더 하나를 대소문자 상관없이 읽는다(가짜 응답 dict 에도 그대로 쓸 수 있게)."""
    headers = getattr(response, "headers", None) or {}
    try:
        value = headers.get(name)
    except Exception:  # noqa: BLE001  (헤더를 dict 처럼 못 쓰는 응답)
        value = None
    if value is not None:
        return str(value)
    try:
        for key, val in dict(headers).items():
            if str(key).lower() == str(name).lower() and val is not None:
                return str(val)
    except Exception:  # noqa: BLE001
        return default
    return default


def release_cache_path(work_dir=None) -> Path:
    """ETag·지난 릴리스 정보 파일 경로(설정이 있는 폴더)."""
    return Path(work_dir or data_dir()) / UPDATE_CACHE_NAME


def load_release_cache(work_dir=None) -> dict:
    """저장해 둔 ETag·릴리스 정보. 없거나 깨졌으면 빈 dict(업데이트를 막지 않는다)."""
    try:
        data = json.loads(release_cache_path(work_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_release_cache(work_dir=None, url: str = "", etag: str = "", tag: str = "", asset=None) -> dict:
    """ETag 와 릴리스 정보를 저장한다(다음 확인 때 If-None-Match 로 보내 304 를 받기 위해).

    쓸 수 없는 폴더·권한 문제로 실패해도 조용히 넘기고, 다음 확인은 ETag 없이 한다.
    """
    entry = {
        "url": str(url or ""),
        "etag": str(etag or ""),
        "tag": str(tag or ""),
        "asset": asset if isinstance(asset, dict) else {},
        "saved_at": datetime.now().isoformat(timespec="seconds"),
    }
    try:
        path = release_cache_path(work_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(entry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        log.debug("ETag 를 저장하지 못했습니다(다음에 ETag 없이 확인): %s", exc)
    return entry


def clear_release_cache(work_dir=None) -> bool:
    """저장한 ETag 를 지우다(강제 확인·릴리스 주소 변경 등)."""
    try:
        release_cache_path(work_dir).unlink(missing_ok=True)
        return True
    except OSError as exc:
        log.debug("ETag 파일을 지우지 못했습니다: %s", exc)
        return False


def fetch_release_info(cfg: dict, timeout: float = 20.0, etag: str = "") -> dict:
    """pc-latest 릴리스의 exe 자산 정보를 읽는다. 실패는 UpdateError 로 원인을 남긴다.

    etag 를 주면 If-None-Match 로 물어본다. 릴리스가 그대로면 GitHub 이 304 로 답하고,
    이때는 응답 본문이 없어 요청 한도(익명 60회/시간)를 쓰지 않는다 → result["not_modified"]=True.
    """
    import requests  # 테스트·--selftest 에서 가짜 모듈로 바꾸기 쉽게 안에서 import

    url = update_api_url(cfg)
    token = github_token(cfg)
    headers = github_headers(cfg)
    if etag:
        headers["If-None-Match"] = str(etag)
    try:
        response = requests.get(url, headers=headers, timeout=timeout)
    except Exception as exc:  # noqa: BLE001  (연결 실패·timeout·DNS)
        raise UpdateError("network", f"업데이트 서버에 연결하지 못했습니다: {exc}") from exc

    status = int(getattr(response, "status_code", 0) or 0)
    if status == 304:
        # 바뀐 것이 없다 — 본문도, 요청 한도도 쓰지 않았다.
        return {
            "tag": "",
            "updated_at": "",
            "asset": None,
            "not_modified": True,
            "etag": response_header(response, "ETag") or str(etag),
        }
    if status == 404:
        if not token:
            raise UpdateError(
                "auth",
                "저장소가 비공개라 업데이트 정보를 읽지 못했습니다(404). "
                "config.json 의 github_token(Contents: Read-only)을 채우면 자동 업데이트가 켜집니다.",
            )
        raise UpdateError("not_found", "'pc-latest' 릴리스나 OpenChatCollector.exe 를 찾지 못했습니다(404). 토큰 권한(Contents: Read)을 확인해 주세요.")
    if status in (401, 403):
        remaining = ""
        try:
            remaining = str(response.headers.get("X-RateLimit-Remaining") or "")
        except Exception:  # noqa: BLE001
            remaining = ""
        if remaining.strip() == "0":
            raise UpdateError("rate_limit", "GitHub 요청 한도를 넘었습니다(403). 다음 시간에 다시 확인하거나 github_token 을 넣어 주세요.")
        raise UpdateError("auth", f"업데이트 정보를 읽을 권한이 없습니다({status}). github_token 을 확인해 주세요.")
    if status >= 400:
        body = str(getattr(response, "text", "") or "")[:150]
        raise UpdateError("http", f"업데이트 확인 실패: HTTP {status} {body}")

    try:
        data = response.json()
    except Exception as exc:  # noqa: BLE001
        raise UpdateError("http", f"업데이트 응답을 해석하지 못했습니다: {exc}") from exc
    if not isinstance(data, dict):
        raise UpdateError("http", "업데이트 응답 형식이 예상과 다릅니다.")

    asset = pick_exe_asset(data.get("assets"))
    if asset is None:
        raise UpdateError("not_found", "'pc-latest' 릴리스에 OpenChatCollector.exe 가 없습니다.")
    return {
        "tag": str(data.get("tag_name") or UPDATE_TAG),
        "updated_at": str(data.get("updated_at") or ""),
        "asset": asset,
        "not_modified": False,
        "etag": response_header(response, "ETag"),
    }


def decide_update(local: dict, asset: dict, tolerance: float = UPDATE_TIME_TOLERANCE) -> tuple:
    """지금 exe 와 릴리스 자산을 비교한다 → (새로 받아야 하는지, 사람이 읽을 이유).

    digest(sha256) 가 있으면 해시로만 판단(가장 확실). 없으면 크기 → 릴리스 시각 순서로 본다.
    """
    digest = parse_digest(asset.get("digest"))
    if digest:
        if digest == str(local.get("sha256") or ""):
            return False, "이미 최신입니다(sha256 일치)"
        return True, "실행 파일과 sha256 이 다릅니다"

    try:
        remote_size = int(asset.get("size") or 0)
    except (TypeError, ValueError):
        remote_size = 0
    local_size = int(local.get("size") or 0)
    if remote_size and local_size and remote_size != local_size:
        return True, f"크기가 다릅니다({local_size:,} → {remote_size:,}바이트)"

    remote_time = parse_iso_time(asset.get("updated_at") or asset.get("created_at"))
    local_time = float(local.get("mtime") or 0)
    if remote_time and local_time and remote_time > local_time + tolerance:
        return True, "릴리스 시각이 실행 파일보다 최근입니다"
    return False, "크기·시각이 같아 최신으로 봅니다"


def download_update(cfg: dict, asset: dict, dest, timeout: float = 120.0, chunk_size: int = 256 * 1024) -> dict:
    """새 exe 를 dest 로 내려받고 크기·sha256 을 검증한다. 검증에 실패하면 파일을 남기지 않는다."""
    import requests

    url = str(asset.get("browser_download_url") or asset.get("url") or "").strip()
    if not url:
        raise UpdateError("not_found", "내려받을 파일 주소가 없습니다.")

    target = Path(dest)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    headers = github_headers(cfg, accept="application/octet-stream")
    digest = hashlib.sha256()
    written = 0

    try:
        response = requests.get(url, headers=headers, timeout=timeout, stream=True, allow_redirects=True)
        status = int(getattr(response, "status_code", 0) or 0)
        if status in (401, 403, 404):
            raise UpdateError("auth", f"새 버전을 내려받지 못했습니다(HTTP {status}). github_token 권한(Contents: Read)을 확인해 주세요.")
        if status >= 400:
            raise UpdateError("http", f"새 버전을 내려받지 못했습니다(HTTP {status}).")
        with open(partial, "wb") as handle:
            for block in response.iter_content(chunk_size):
                if not block:
                    continue
                handle.write(block)
                digest.update(block)
                written += len(block)
    except UpdateError:
        partial.unlink(missing_ok=True)
        raise
    except Exception as exc:  # noqa: BLE001  (도중에 끊김·timeout)
        partial.unlink(missing_ok=True)
        raise UpdateError("network", f"내려받는 중에 연결이 끊겼습니다: {exc}") from exc

    expected_size = 0
    try:
        expected_size = int(asset.get("size") or 0)
    except (TypeError, ValueError):
        expected_size = 0
    if expected_size and written != expected_size:
        partial.unlink(missing_ok=True)
        raise UpdateError("verify", f"내려받은 크기가 다릅니다({written} ≠ {expected_size}바이트).")
    expected_digest = parse_digest(asset.get("digest"))
    if expected_digest and digest.hexdigest() != expected_digest:
        partial.unlink(missing_ok=True)
        raise UpdateError("verify", "내려받은 파일의 sha256 이 릴리스 정보와 다릅니다(전송 중 손상).")
    if written < 100 * 1024:
        partial.unlink(missing_ok=True)
        raise UpdateError("verify", f"내려받은 파일이 너무 작습니다({written}바이트).")

    os.replace(partial, target)
    return {"path": str(target), "size": written, "sha256": digest.hexdigest()}


def cleanup_leftover_files(directory=None) -> list:
    """지난 업데이트가 남긴 파일(*.new · *.exe.old · update_collector.bat)을 지운다."""
    base = Path(directory or app_dir())
    exe_name = Path(sys.executable).name if is_frozen() else f"{APP_NAME}.exe"
    names = [
        f"{exe_name}{UPDATE_NEW_SUFFIX}",
        f"{exe_name}{UPDATE_NEW_SUFFIX}.part",
        f"{exe_name}{UPDATE_OLD_SUFFIX}",
        f"{exe_name}.old",
        UPDATE_BATCH_NAME,
    ]
    removed: list = []
    for name in names:
        path = base / name
        try:
            if not path.is_file():
                continue
            # 방금 띄운 교체 배치는 cmd 가 아직 읽고 있을 수 있어 1분은 건너뛴다(스스로 지움)
            if name == UPDATE_BATCH_NAME and (time.time() - path.stat().st_mtime) < 60:
                continue
            path.unlink()
            removed.append(name)
        except OSError as exc:
            log.debug("남은 파일을 지우지 못했습니다(%s): %s", name, exc)
    try:
        for path in base.glob("*.exe.old*"):
            if path.is_file():
                path.unlink()
                removed.append(path.name)
    except OSError as exc:
        log.debug("*.exe.old 정리 실패: %s", exc)
    if removed:
        log.info("지난 업데이트가 남긴 파일을 정리했습니다: %s", ", ".join(dict.fromkeys(removed)))
    return removed


def _batch_arg(arg) -> str:
    """배치 파일에 넣을 인자 하나 — 따옴표·특수문자는 걷어내 안전하게."""
    text = str(arg)
    for ch in ('"', "&", "|", "<", ">", "^", "\r", "\n", "\t"):
        text = text.replace(ch, "")
    text = text.replace("%", "%%")
    return f'"{text}"' if " " in text else text


def _same_folder(a, b) -> bool:
    """두 경로가 같은 폴더인지 — 구분자·대소문자 차이는 무시한다."""

    def key(value):
        text = os.path.abspath(str(value))
        return os.path.normcase(text.rstrip("\\/"))

    try:
        return key(a) == key(b)
    except (OSError, ValueError):  # 아주 이상한 경로 — 글자 그대로 비교
        return str(a) == str(b)


def batch_file_encoding() -> str:
    """교체 배치를 쓸 인코딩 — cmd.exe 가 읽는 Windows 로캘 코드페이지(cp949/mbcs).

    v1.2.3: chcp 65001 을 쓰지 않고 배치 자체를 로캘 인코딩으로 쓴다. cmd.exe 는 배치
    파일을 콘솔 코드페이지로 읽기 때문에, UTF-8 로 쓴 한글 경로(...\\김지훈\\...)는
    CP949 환경에서 깨져 `move /y` 가 끝없이 실패했다.
    """
    if not IS_WINDOWS:
        # Linux/macOS(검증·개발) 에서는 로캘 그대로 — 배치를 실제로 돌리지 않는다
        return "utf-8"
    try:
        enc = locale.getpreferredencoding(False) or ""
    except Exception:  # noqa: BLE001  (로캘을 읽지 못하는 환경)
        enc = ""
    # PYTHONUTF8·'유니코드 UTF-8' 설정에서는 로캘이 utf-8 로 보이지만 cmd.exe 는 ANSI 코드페이지를
    # 쓴다 → 그때는 mbcs(ANSI 코드페이지, 한글 Windows 는 cp949)로 쓴다.
    if not enc or enc.lower().replace("_", "-") in ("utf-8", "utf8", "utf-8-sig"):
        enc = "mbcs"
    return enc


def write_update_batch(batch, text: str) -> str:
    """교체 배치 본문을 로캘 인코딩으로 쓴다. 쓴 인코딩 이름을 돌려준다.

    로캘 코드페이지에 없는 글자(영문 Windows 에서의 한글 경로 등)가 있으면 그때만
    UTF-8 로 쓰고 `chcp 65001` 을 첫 줄 뒤에 넣는다(v1.2.2 까지의 방식).
    """
    batch = Path(batch)
    enc = batch_file_encoding()
    try:
        batch.write_bytes(text.encode(enc))
        return enc
    except (UnicodeEncodeError, LookupError):
        lines = text.split("\r\n")
        at = 1 if lines and lines[0].strip().lower() == "@echo off" else 0
        lines.insert(at, UPDATE_BATCH_CHCP_UTF8)
        batch.write_bytes("\r\n".join(lines).encode("utf-8"))
        log.warning(
            "교체 배치를 %s 로 쓸 수 없는 글자가 있어 UTF-8(%s)로 대신 썼습니다.",
            enc,
            UPDATE_BATCH_CHCP_UTF8,
        )
        return "utf-8"


def build_update_batch(target, new_file, args=None, wait_seconds: int = 5, retries: int = 20, batch_dir=None) -> str:
    """교체용 배치 스크립트 본문: cd /d "%~dp0" → ping 대기 → move /y → 새 exe 실행 → bat 자기 삭제.

    v1.2.3: 배치가 대상 exe·새 파일과 같은 폴더에서 돌면 `TARGET`·`NEWFILE` 에 **파일명만** 적는다.
    그러면 `C:\\Users\\김지훈\\Downloads\\...` 같은 한글 경로가 배치 안에 들어가지 않아
    cmd.exe 코드페이지와 상관없이 교체가 된다. 폴더가 다르면 전체 경로를 쓴다.

    batch_dir: 배치 파일을 두는 폴더(기본: target 폴더). start_update_batch 가 넘긴다.
    """
    target = Path(target)
    new_file = Path(new_file)
    batch_dir = Path(batch_dir) if batch_dir is not None else target.parent
    same_folder = _same_folder(target.parent, batch_dir) and _same_folder(new_file.parent, target.parent)
    target_value = target.name if same_folder else str(target)
    new_value = new_file.name if same_folder else str(new_file)
    restart_args = " ".join(_batch_arg(arg) for arg in (args or []) if str(arg).strip())
    start_line = f'start "" "%TARGET%"' + (f" {restart_args}" if restart_args else "")
    lines = [
        "@echo off",
        "setlocal",
        f"rem {APP_NAME} v{VERSION} 자동 업데이트 - 새 exe 로 바꾸고 다시 실행합니다.",
        # 배치를 띄운 곳과 상관없이 '배치가 있는 폴더'를 작업 폴더로 고정한다(상대 파일명 전제)
        'cd /d "%~dp0"',
        f'set "TARGET={target_value}"',
        f'set "NEWFILE={new_value}"',
        "set /a TRY=0",
        f"ping -n {max(2, int(wait_seconds) + 1)} 127.0.0.1 >nul",
        ":retry",
        "set /a TRY+=1",
        'move /y "%NEWFILE%" "%TARGET%" >nul 2>&1',
        "if not errorlevel 1 goto done",
        f"if %TRY% GEQ {max(1, int(retries))} goto failed",
        "ping -n 3 127.0.0.1 >nul",
        "goto retry",
        ":done",
        start_line,
        f'echo [%date% %time%] v{VERSION} → 새 실행 파일로 교체 완료 >> "%~dp0update.log"',
        "goto cleanup",
        ":failed",
        f'echo [%date% %time%] 새 실행 파일로 바꾸지 못했습니다(TRY=%TRY%) - OpenChatCollector.exe.new 를 직접 덮어쓸 수 있습니다. >> "%~dp0update.log"',
        f"echo [{APP_NAME}] 새 실행 파일로 바꾸지 못했습니다. OpenChatCollector.exe.new 를 직접 덮어쓰거나 다시 실행해 주세요.",
        "ping -n 8 127.0.0.1 >nul",
        ":cleanup",
        '(goto) 2>nul & del "%~f0"',
        "",
    ]
    return "\r\n".join(lines)


def start_update_batch(target, new_file, args=None, work_dir=None) -> Path:
    """교체 배치를 만들어 띄운다(Windows 만). 띄우고 나면 현재 프로세스는 종료해야 한다."""
    if not IS_WINDOWS:
        raise UpdateError("platform", "자동 업데이트 교체는 Windows 에서만 동작합니다.")
    base = Path(work_dir or app_dir())
    base.mkdir(parents=True, exist_ok=True)
    batch = base / UPDATE_BATCH_NAME
    encoding = write_update_batch(batch, build_update_batch(target, new_file, args=args, batch_dir=base))
    # 콘솔을 새로 띄워 이 프로세스가 끝나도 계속 움직이게 한다.
    DETACHED_PROCESS = 0x00000008
    CREATE_NEW_PROCESS_GROUP = 0x00000200
    subprocess.Popen(  # noqa: S603,S607  (우리가 방금 만든 bat 파일)
        ["cmd.exe", "/c", str(batch)],
        cwd=str(batch.parent),
        creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
        close_fds=True,
    )
    log.info("교체 스크립트를 띄웠습니다: %s (%s 인코딩)", batch, encoding)
    return batch


def check_for_update(
    cfg: dict,
    allow_apply: bool = True,
    restart_args=None,
    work_dir=None,
    exe_path=None,
    require_frozen: bool = True,
    force: bool = False,
) -> dict:
    """업데이트를 한 번 확인한다. allow_apply 이면 검증 후 교체 스크립트까지 띄운다.

    force=True 면 확인 간격과 ETag 를 무시하고 릴리스 응답을 그대로 받아 온다
    (--update-now · 콘솔의 u/restart). 그때만 요청 한도를 1회 쓴다.

    반환: {"status": up-to-date|available|updated|skipped|error, ...}
    네트워크·권한 문제는 예외를 올리지 않고 status=error 로 알려 수집을 막지 않는다.
    """
    if require_frozen and not is_frozen():
        return {"status": "skipped", "detail": "실행 파일(.exe)이 아니라 자동 업데이트를 건너뜁니다"}

    exe = Path(exe_path or sys.executable)
    url = update_api_url(cfg)
    cached = {}
    etag = ""
    if not force:
        cached = load_release_cache(work_dir)
        # 릴리스 주소가 바뀌었거나(update_check_url·update_repo) 저장한 값이 없으면 ETag 없이 묻는다
        if str(cached.get("url") or "") == url:
            etag = str(cached.get("etag") or "")
        else:
            cached = {}

    try:
        info = fetch_release_info(cfg, etag=etag)
    except UpdateError as exc:
        log.warning("자동 업데이트 확인 실패(%s): %s", exc.kind, exc)
        return {"status": "error", "kind": exc.kind, "detail": str(exc)}

    if info.get("not_modified"):
        # 304 — 릴리스가 그대로다. 내려받을 것도, exe 를 해시할 것도 없고 요청 한도도 쓰지 않았다.
        # 1분마다 돌기 때문에 INFO 로 적으면 콘솔이 도배된다 → DEBUG 로만 남긴다.
        log.debug("자동 업데이트: 릴리스가 그대로입니다(304, ETag 일치) — 최신으로 봅니다.")
        return {
            "status": "up-to-date",
            "detail": "릴리스가 그대로입니다(304)",
            "not_modified": True,
            "etag": info.get("etag") or etag,
            "asset": cached.get("asset") if isinstance(cached.get("asset"), dict) else {},
        }

    asset = info["asset"]
    try:
        local = local_file_info(exe)
    except OSError as exc:
        log.warning("자동 업데이트: 실행 파일을 읽지 못했습니다(%s) — 건너뜁니다.", exc)
        return {"status": "error", "kind": "local", "detail": f"실행 파일을 읽지 못했습니다: {exc}"}

    needs_update, reason = decide_update(local, asset)
    log.info(
        "자동 업데이트 확인: 현재 v%s(%s, %s) · 릴리스 %s · %s",
        VERSION,
        format_size(local.get("size")),
        str(local.get("sha256") or "")[:12],
        info.get("tag"),
        reason,
    )
    if not needs_update:
        # 여기서만 ETag 를 저장한다 — '지금 exe = 이 릴리스' 를 확인한 순간에만 저장해야
        # 내려받기·교체가 실패해도 다음 확인이 304 에 막혀 멈추는 일이 없다.
        save_release_cache(work_dir, url=url, etag=info.get("etag") or "", tag=info.get("tag") or "", asset=asset)
        return {"status": "up-to-date", "detail": reason, "asset": asset, "local": local, "etag": info.get("etag") or ""}
    if not allow_apply:
        return {"status": "available", "detail": reason, "asset": asset, "local": local}

    new_path = exe.with_name(exe.name + UPDATE_NEW_SUFFIX)
    try:
        got = download_update(cfg, asset, new_path)
    except UpdateError as exc:
        log.warning("자동 업데이트 내려받기 실패(%s): %s — 이번 회차는 그대로 수집합니다.", exc.kind, exc)
        return {"status": "error", "kind": exc.kind, "detail": str(exc), "asset": asset}

    if got["sha256"] == str(local.get("sha256") or ""):
        # digest 없이 시각으로만 판단했는데 실제로는 같은 파일이었던 경우
        Path(got["path"]).unlink(missing_ok=True)
        log.info("자동 업데이트: 내려받아 보니 지금 파일과 같습니다 — 그대로 둡니다.")
        save_release_cache(work_dir, url=url, etag=info.get("etag") or "", tag=info.get("tag") or "", asset=asset)
        return {"status": "up-to-date", "detail": "내려받은 파일이 지금과 같습니다", "asset": asset}

    try:
        batch = start_update_batch(exe, new_path, args=restart_args, work_dir=work_dir)
    except UpdateError as exc:
        log.warning("자동 업데이트: 교체를 시작하지 못했습니다(%s) — 다음에 다시 시도합니다.", exc)
        return {"status": "error", "kind": exc.kind, "detail": str(exc), "asset": asset}
    except Exception as exc:  # noqa: BLE001
        log.warning("자동 업데이트: 교체 스크립트를 띄우지 못했습니다(%s) — 다음에 다시 시도합니다.", exc)
        return {"status": "error", "kind": "apply", "detail": str(exc), "asset": asset}

    log.info(
        "새 버전을 내려받아 검증했습니다(sha256 %s…, %s). 교체 뒤 새 실행 파일로 다시 시작합니다.",
        got["sha256"][:12],
        format_size(got["size"]),
    )
    return {
        "status": "updated",
        "detail": reason,
        "asset": asset,
        "sha256": got["sha256"],
        "size": got["size"],
        "batch": str(batch),
        "new_file": got["path"],
    }


def maybe_auto_update(cfg: dict, restart_args=None, work_dir=None, force: bool = False, now: Optional[float] = None, exe_path=None) -> dict:
    """설정·실행 형태·확인 간격을 보고 필요할 때만 확인한다(수집을 막지 않는다)."""
    global _last_update_check
    if not is_frozen():
        return {"status": "skipped", "detail": "실행 파일(.exe)이 아니라 자동 업데이트를 건너뜁니다"}
    if not force and not as_bool(cfg.get("auto_update"), True):
        return {"status": "disabled", "detail": "config.json 의 auto_update 가 false 입니다"}

    try:
        minutes = float(int(cfg.get("update_check_minutes") if cfg.get("update_check_minutes") is not None else UPDATE_CHECK_MINUTES_DEFAULT))
    except (TypeError, ValueError):
        minutes = float(UPDATE_CHECK_MINUTES_DEFAULT)
    current = time.time() if now is None else float(now)
    if not force and minutes > 0 and _last_update_check and (current - _last_update_check) < minutes * 60:
        return {"status": "throttled", "detail": f"{int(minutes)}분에 한 번만 확인합니다"}

    _last_update_check = current
    try:
        return check_for_update(
            cfg,
            allow_apply=True,
            restart_args=restart_args,
            work_dir=work_dir,
            exe_path=exe_path,
            force=force,
        )
    except Exception as exc:  # noqa: BLE001  (예상 못 한 오류도 수집을 막지 않는다)
        log.warning("자동 업데이트 확인 중 예상 못 한 문제(무시하고 수집 계속): %s", exc)
        log.debug("%s", traceback.format_exc())
        return {"status": "error", "kind": "unexpected", "detail": str(exc)}


def describe_update_setting(cfg: dict) -> str:
    """--selftest 에 찍을 자동 업데이트 설정 한 줄."""
    if not as_bool(cfg.get("auto_update"), True):
        return "꺼짐 (config.json auto_update=false)"
    try:
        minutes = int(cfg.get("update_check_minutes") if cfg.get("update_check_minutes") is not None else UPDATE_CHECK_MINUTES_DEFAULT)
    except (TypeError, ValueError):
        minutes = UPDATE_CHECK_MINUTES_DEFAULT
    token = "있음" if github_token(cfg) else "없음 (비공개 저장소면 확인 불가)"
    every = f"{minutes}분마다 확인" if minutes > 0 else "매 회차 확인"
    return f"켜짐 · {every} · 토큰 {token} · {update_api_url(cfg)}"


def describe_update_status(result: dict) -> str:
    """--check-update · --update-now 출력용 한 줄 설명."""
    status = str(result.get("status") or "")
    detail = str(result.get("detail") or "")
    asset = result.get("asset") or {}
    extra = ""
    if asset:
        digest = parse_digest(asset.get("digest"))
        extra = f" · 릴리스 파일 {format_size(asset.get('size'))}"
        if digest:
            extra += f" · sha256 {digest[:12]}…"
    words = {
        "up-to-date": "최신입니다",
        "available": "새 버전이 있습니다(내려받지 않음)",
        "updated": "새 버전으로 교체를 시작합니다",
        "skipped": "건너뜀",
        "disabled": "자동 업데이트가 꺼져 있습니다",
        "throttled": "확인 간격이 되지 않아 건너뜀",
        "error": "확인하지 못했습니다",
    }
    label = words.get(status, status)
    return f"{label} — {detail}{extra}" if detail else f"{label}{extra}"


# --------------------------------------------------------------------------------------
# 대기 중 콘솔 명령 · 1분 주기 확인 (v1.2.2)
# --------------------------------------------------------------------------------------
#: 수집 사이 대기 중에 새 버전을 확인하는 주기(초). 30분을 통째로 자지 않고 60초마다 깬다.
UPDATE_IDLE_CHECK_SECONDS = 60.0
#: 대기 중 콘솔에 이 말을 치고 엔터를 누르면 기다리지 않고 바로 업데이트를 확인한다.
MANUAL_UPDATE_COMMANDS = ("restart", "update", "r", "u")
#: 대기 안내 줄에 함께 보여 줄 한 줄
CONSOLE_UPDATE_HINT = "(대기 중 'u' 또는 'restart' + Enter 입력 시 즉시 업데이트)"


def parse_console_command(text) -> str:
    """'u' · 'update' · 'r' · 'restart' (앞뒤 공백·대소문자 무시) → 'update', 그 밖에는 ''."""
    word = str(text or "").strip().strip("'\"").lower()
    return "update" if word in MANUAL_UPDATE_COMMANDS else ""


class ConsoleCommandWatcher:
    """대기 중에도 콘솔 입력을 받아 두는 백그라운드 읽기(v1.2.2).

    sys.stdin.readline() 을 데몬 스레드에서 돌려 엔터가 들어오는 즉시 큐에 넣는다.
    그래서 대기 중에 막혀 있지 않고, 몇 시간을 자고 있어도 바로 반응한다.

    · 콘솔이 없는 곳(백그라운드 실행·서비스·테스트·stdin 리다이렉트)에서는 readline 이
      EOFError/OSError/빈 줄로 끝나 스레드만 조용히 사라진다 — 대기 루프는 지금처럼 그냥 잔다.
    · 이 스레드는 버린 줄을 조용히 무시하고, 어떤 경우에도 예외를 밖으로 내보내지 않는다.
    """

    def __init__(self, stream=None):
        self.stream = stream
        self.queue: "queue.Queue" = queue.Queue()
        self.closed = threading.Event()
        self._command_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> "ConsoleCommandWatcher":
        if self._thread is not None:
            return self
        try:
            thread = threading.Thread(target=self._read_loop, name="console-input", daemon=True)
            thread.start()
            self._thread = thread
        except Exception as exc:  # noqa: BLE001  (스레드를 못 만들면 입력 기능만 끈다)
            log.debug("콘솔 입력을 받지 못했습니다(무시하고 계속): %s", exc)
            self._thread = None
        return self

    @property
    def active(self) -> bool:
        """입력을 받고 있는 중인지 — 콘솔이 없어 스레드가 끝났으면 False."""
        return self._thread is not None and self._thread.is_alive()

    def _read_loop(self) -> None:
        stream = self.stream if self.stream is not None else sys.stdin
        while not self.closed.is_set():
            try:
                line = stream.readline()
            except (EOFError, OSError, ValueError, AttributeError):
                return
            if not line:  # EOF — 콘솔이 없는 곳(백그라운드·리다이렉트). 조용히 끝난다.
                return
            if parse_console_command(line):
                self.queue.put("update")
                self._command_event.set()

    def has_command(self) -> bool:
        return self._command_event.is_set()

    def take(self) -> str:
        """쌓인 명령을 모두 비우고 하나라도 있었으면 'update'."""
        found = ""
        while True:
            try:
                found = self.queue.get_nowait()
            except queue.Empty:
                break
            else:
                found = found or "update"
        self._command_event.clear()
        return "update" if found else ""

    def close(self) -> None:
        self.closed.set()


def _sleep_until_command(seconds: float, watcher=None, sleep_func=None) -> bool:
    """seconds 만큼 자되, 콘솔 명령이 들어오면 그 자리에서 깨어 True."""
    sleep = sleep_func or time.sleep
    remaining = max(0.0, float(seconds))
    if watcher is None:
        sleep(remaining)
        return False
    while remaining > 0:
        if watcher.has_command():
            return True
        chunk = min(1.0, remaining)
        sleep(chunk)
        remaining -= chunk
    return watcher.has_command()


def wait_for_next_cycle(
    total_seconds: float,
    on_tick=None,
    watcher=None,
    slice_seconds: float = UPDATE_IDLE_CHECK_SECONDS,
    sleep_func=None,
) -> dict:
    """다음 수집까지 기다리되, 60초 조각마다 on_tick() 으로 새 버전을 확인한다(v1.2.2).

    · 조각이 끝날 때마다 on_tick() 을 부른다. on_tick 이 True 를 돌려주면(새 버전이 준비됨)
      남은 시간을 버리고 바로 끝낸다 → 교체·재시작이 30분을 기다리지 않는다.
    · 기다리는 중 콘솔에 'u'/'restart' 를 치면 조각을 마저 자지 않고 바로 끝낸다(reason=command).

    반환: {"reason": "timeout"|"update"|"command", "waited": 기다린 초, "ticks": 확인한 횟수}
    """
    budget = max(0.0, float(total_seconds))
    step = max(1.0, float(slice_seconds))
    waited = 0.0
    ticks = 0
    reason = "timeout"
    while waited < budget:
        chunk = min(step, budget - waited)
        if _sleep_until_command(chunk, watcher=watcher, sleep_func=sleep_func):
            reason = "command"
            break
        waited += chunk
        ticks += 1
        if on_tick is not None:
            try:
                stop = bool(on_tick())
            except Exception as exc:  # noqa: BLE001  (확인 실패로 대기·수집을 망치지 않는다)
                log.warning("대기 중 업데이트 확인 실패(무시하고 계속): %s", exc)
                log.debug("%s", traceback.format_exc())
                stop = False
            if stop:
                reason = "update"
                break
    return {"reason": reason, "waited": waited, "ticks": ticks}


def manual_update_check(cfg: dict, restart_args=None, work_dir=None, exe_path=None) -> str:
    """콘솔에서 u/restart 를 받았을 때 한 번 확인한다(v1.2.2).

    확인 간격·ETag 를 무시하고(force) 지금 릴리스 상태를 그대로 받아 온다.
    반환: "update"(교체·재시작이 준비됨 — 이 프로세스는 끝낸다) 또는 "collect"(그 자리에서 한 번 더 수집)
    """
    log.info("콘솔 명령을 받았습니다 — 기다리지 않고 바로 업데이트를 확인합니다.")
    result = maybe_auto_update(cfg, restart_args=restart_args, work_dir=work_dir, force=True, exe_path=exe_path)
    status = str(result.get("status") or "")
    if status == "updated":
        log.info("새 버전을 준비했습니다. 몇 초 뒤 새 버전이 새 창으로 열립니다.")
        return "update"
    if status == "up-to-date":
        log.info("이미 최신 버전입니다 — 기다리지 않고 바로 한 번 수집합니다.")
    elif status == "skipped":
        log.info("실행 파일(.exe)이 아니라 자동 업데이트를 건너뜁니다 — 바로 한 번 수집합니다.")
    elif status == "disabled":
        log.info("자동 업데이트가 꺼져 있습니다(config.json auto_update=false) — 바로 한 번 수집합니다.")
    else:
        log.info("업데이트를 확인하지 못했습니다(%s) — 바로 한 번 수집합니다.", result.get("detail") or status)
    return "collect"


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
    parser.add_argument("--check-update", action="store_true", help="새 버전이 있는지만 확인(내려받지 않음)")
    parser.add_argument("--update-now", action="store_true", help="지금 확인하고 새 버전이 있으면 바로 교체·재시작")
    parser.add_argument("--config", default="", help="다른 설정 파일 경로")
    parser.add_argument("--verbose", action="store_true", help="자세한 로그")
    args = parser.parse_args(argv)
    # 업데이트 교체 뒤 새 exe 를 띄울 때 넘길 인자(확인용 플래그는 빼고 원래대로 돌게)
    launch_args = [a for a in (sys.argv[1:] if argv is None else list(argv)) if a not in ("--check-update", "--update-now")]

    setup_logging(args.verbose)

    if args.list_windows:
        list_windows(Path(args.config).resolve() if args.config else None)
        return 0
    if args.selftest:
        return selftest()

    cfg_path = Path(args.config).resolve() if args.config else config_path()
    cfg = load_config(cfg_path)
    if cfg:
        # v1.2.7: 옛 세대 설정이면 5,000줄 한도를 무제한으로 올리고, 커서를 1회 비워 백필한다.
        # (--setup 보다 먼저 해야 설정을 다시 저장하면서 백필 표시가 지워지지 않는다.)
        try:
            apply_startup_migrations(cfg, cfg_path)
        except Exception as exc:  # noqa: BLE001  (설정 폴더 권한 문제로 수집을 막지 않는다)
            log.warning("설정 승계(백필 준비)를 마치지 못했습니다: %s", exc)
    if args.test_worker:
        if not cfg:
            print("설정 파일이 없습니다. 먼저 실행해 설정을 만들어 주세요.")
            return 2
        return test_worker(cfg)

    # 자동 업데이트 확인·교체 (설정이 없으면 확인할 것이 없다)
    if args.check_update or args.update_now:
        if not cfg:
            print("설정 파일이 없습니다. 먼저 실행해 설정을 만들어 주세요.")
            return 2
        print(f"{APP_NAME} v{VERSION} — 자동 업데이트 확인")
        print(f"  실행 파일 : {sys.executable} ({'exe' if is_frozen() else '스크립트'})")
        print(f"  배포 주소 : {update_api_url(cfg)}")
        print(f"  설정      : {describe_update_setting(cfg)}")
        result = check_for_update(
            cfg,
            allow_apply=bool(args.update_now),
            restart_args=launch_args,
            work_dir=data_dir(),
            require_frozen=bool(args.update_now),
            # --update-now 는 ETag·간격 없이 지금 릴리스 상태를 그대로 받아 온다(강제 최신 확인)
            force=True,
        )
        print(f"  결과      : {describe_update_status(result)}")
        if result.get("status") == "updated":
            print("  몇 초 뒤 새 실행 파일로 다시 시작합니다. 이 창은 닫아도 됩니다.")
            return 0
        return 0 if result.get("status") in ("up-to-date", "available", "skipped", "disabled") else 1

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
    restart_args = launch_args

    log.info("=" * 60)
    log.info("%s v%s 시작 — 주기 %d분, 수집 범위 %s", APP_NAME, VERSION, interval, describe_room_mode(cfg.get("room_title_keyword")))
    log.info("Worker: %s", normalize_worker_url(cfg.get("worker_url") or ""))
    log.info("로그 파일: %s", data_dir() / "collector.log")
    log.info("자동 업데이트: %s", describe_update_setting(cfg) if is_frozen() else "건너뜀 (스크립트로 실행 중)")
    if is_frozen() and as_bool(cfg.get("auto_update"), True):
        log.info("대기 중에는 %.0f초마다 새 버전을 확인합니다 — 'u'/'restart' + Enter 로 바로 확인", UPDATE_IDLE_CHECK_SECONDS)
    log.info("=" * 60)

    # 지난 업데이트가 남긴 파일(.new·.exe.old·bat) 정리 — exe 폴더와 설정 폴더 둘 다
    for folder in dict.fromkeys([data_dir(), app_dir()]):
        try:
            cleanup_leftover_files(folder)
        except Exception as exc:  # noqa: BLE001  (정리 실패로 수집을 막지 않는다)
            log.debug("남은 파일 정리 실패(%s): %s", folder, exc)

    auth_hint_shown = {"done": False}

    def update_gate():
        """필요하면 업데이트를 확인·적용한다. 적용했으면 True(이 프로세스는 끝낸다)."""
        result = maybe_auto_update(cfg, restart_args=restart_args, work_dir=data_dir())
        if result.get("status") == "updated":
            log.info("업데이트가 준비되어 이 창을 닫습니다. 몇 초 뒤 새 버전이 새 창으로 열립니다.")
            return True
        if result.get("status") == "error" and result.get("kind") == "auth" and not auth_hint_shown["done"]:
            # 1분마다 확인하므로 이 안내는 한 번만 남긴다(콘솔 도배 금지)
            auth_hint_shown["done"] = True
            log.info(
                "자동 업데이트는 github_token 을 넣어야 확인됩니다 — "
                "GitHub → Settings → Developer settings → Fine-grained tokens → Contents: Read-only"
            )
        return False

    if args.once:
        if update_gate():
            return 0
        try:
            run_once(cfg, state)
            return 0
        except Exception:  # noqa: BLE001
            log.error("수집 실패:\n%s", traceback.format_exc())
            return 1

    # 대기 중 콘솔 명령(u/restart)을 받아 두는 스레드 — 대기를 막지 않는다(v1.2.2)
    watcher = ConsoleCommandWatcher().start()

    while True:
        if update_gate():
            return 0
        try:
            run_once(cfg, state)
        except KeyboardInterrupt:
            log.info("사용자가 멈췄습니다. 종료합니다.")
            return 0
        except Exception as exc:  # noqa: BLE001
            log.error("수집 중 문제가 생겼습니다: %s", exc)
            log.debug("%s", traceback.format_exc())
        log.info(
            "다음 수집: %s (약 %d분 뒤) — 창을 닫지 마세요. %s",
            next_run_text(interval),
            interval,
            CONSOLE_UPDATE_HINT if watcher.active else "",
        )
        try:
            # 30분을 통째로 자지 않고 60초마다 깨어 새 버전을 확인한다(v1.2.2)
            outcome = wait_for_next_cycle(interval * 60, on_tick=update_gate, watcher=watcher)
        except KeyboardInterrupt:
            log.info("사용자가 멈췄습니다. 종료합니다.")
            return 0
        if outcome["reason"] == "update":
            return 0
        if outcome["reason"] == "command":
            watcher.take()
            if manual_update_check(cfg, restart_args=restart_args, work_dir=data_dir()) == "update":
                return 0
            log.info("바로 수집합니다.")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)

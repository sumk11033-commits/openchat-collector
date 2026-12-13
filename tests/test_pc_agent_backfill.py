#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v1.2.7 검증 (pytest)

- 한 회차 업로드 한도 기본값이 0(무제한)이고, 0 을 넣어도 5,000 으로 덮어쓰지 않는다
- 5,000줄을 넘는 방(예: 로켓그로스 17,892줄 + 새 줄)도 자르지 않고 전부 보낸다
- 옛 config.json(config_version 2, max_lines_per_run 5000)을 읽으면 0·3 으로 자동 승계
- 그때 state.json 의 방별 커서를 1회만 비워, 제한 때문에 건너뛴 옛 줄이 다음 회차에 전부 다시 올라간다
- 두 번째부터는 다시 비우지 않는다(중복 백필 방지)
- 사용자가 직접 정한 한도(예: 3000)는 건드리지 않는다
- 내부 표시(_backfill_pending)는 config.json 에 쓰지 않는다
"""
import json
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pc-agent"))
import collector as C  # noqa: E402


# --------------------------------------------------------------------------------------
# 도우미
# --------------------------------------------------------------------------------------
class FakeResponse:
    def __init__(self, payload):
        self.status_code = 200
        self.text = json.dumps(payload)
        self._payload = payload

    def json(self):
        return self._payload


class FakeRequests(types.ModuleType):
    def __init__(self):
        super().__init__("requests")
        self.calls = []
        self.__version__ = "fake"
        #: 이미 서버에 있는 줄은 Worker 가 inserted 0 으로 답한다(v1.1.0 skipped_existing)
        self.already_stored = set()

    def post(self, url, json=None, headers=None, timeout=None):  # noqa: A002
        lines = list(json["lines"])
        self.calls.append({"url": url, "room": json["room"], "lines": lines, "headers": headers})
        inserted = sum(1 for line in lines if line not in self.already_stored)
        return FakeResponse({"ok": True, "received": len(lines), "inserted": inserted})

    def get(self, *args, **kwargs):  # noqa: ARG002
        return FakeResponse({"ok": True})


def install_fake_requests(monkeypatch):
    fake = FakeRequests()
    monkeypatch.setitem(sys.modules, "requests", fake)
    return fake


def fake_export_dir(monkeypatch, lines):
    """Ctrl+S 저장을 흉내 낸다 — 방 창(hwnd)마다 같은 대화 파일을 쓴다."""
    exported = {"count": 0, "lines": list(lines)}

    def _export(cfg, win, room_label=""):
        exported["count"] += 1
        path = Path(cfg["export_dir"]) / f"{win.hwnd}.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(exported["lines"]) + "\n", encoding="utf-8")
        return path

    monkeypatch.setattr(C, "export_chat", _export)
    return exported


def use_fake_windows(monkeypatch, titles):
    windows = [
        C.WinInfo(hwnd=100 + index, title=title, class_name="EVA_Window_Dblclk", pid=99, process="KakaoTalk.exe", minimized=False)
        for index, title in enumerate(titles)
    ]
    monkeypatch.setattr(C, "IS_WINDOWS", True)
    monkeypatch.setattr(C, "is_session_locked", lambda: False)
    monkeypatch.setattr(C, "wait_until_idle", lambda *a, **k: True)
    monkeypatch.setattr(C, "dismiss_kakao_export_popups", lambda *a, **k: 0)
    monkeypatch.setattr(C, "find_room_windows", lambda *a, **k: list(windows))
    monkeypatch.setattr(C, "enum_windows", lambda: list(windows))
    monkeypatch.setattr(C, "list_kakao_windows", lambda: list(windows))
    return windows


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def legacy_config(tmp_path, **overrides):
    """v1.2.6 까지의 PC 에 있던 config.json 모양 그대로."""
    data = {
        "worker_url": "https://x.workers.dev",
        "ingest_token": "tok",
        "room_title_keyword": "",
        "exclude_room_keywords": "",
        "room_name": "",
        "interval_minutes": 10,
        "export_dir": str(tmp_path / "exports"),
        "state_file": str(tmp_path / "state.json"),
        "chunk_size": 100,
        "max_lines_per_run": 5000,
        "config_version": 2,
    }
    data.update(overrides)
    return write_json(tmp_path / "config.json", data)


def rocket_lines(count=17892):
    return [f"2026-12-12 10:00:00, 이웃 : 로켓그로스 정보 {i}" for i in range(count)]


# --------------------------------------------------------------------------------------
# 기본값·한도 읽기
# --------------------------------------------------------------------------------------
def test_default_limit_is_unlimited():
    assert C.DEFAULT_CONFIG["max_lines_per_run"] == 0
    assert C.CONFIG_VERSION == 3
    assert C.VERSION == "1.2.7"


@pytest.mark.parametrize(
    "value,expected",
    [
        (0, 0),
        (None, 0),
        ("", 0),
        (-5, 0),
        ("0", 0),
        ("abc", 0),  # 잘못된 값은 자르지 않는다(무제한)
        (5000, 5000),
        ("3000", 3000),
        ("1200.0", 1200),
    ],
)
def test_max_lines_setting(value, expected):
    assert C.max_lines_setting(value) == expected


def test_example_config_is_unlimited():
    """config.example.json 도 무제한(0)·세대 3 이어야 새로 설치한 PC 가 그대로 쓴다."""
    example = read_json(ROOT / "pc-agent" / "config.example.json")
    assert example["max_lines_per_run"] == 0
    assert example["config_version"] == 3


# --------------------------------------------------------------------------------------
# config_version 2 → 3 승계
# --------------------------------------------------------------------------------------
def test_legacy_config_upgraded_to_unlimited(tmp_path):
    path = legacy_config(tmp_path)
    cfg = C.load_config(path)
    assert cfg["max_lines_per_run"] == 0
    assert cfg["config_version"] == 3
    assert cfg.get(C.BACKFILL_PENDING_KEY) is True
    # 파일은 아직 그대로다 — 실제 저장은 apply_startup_migrations 가 한다(수집 전에 1회).
    assert read_json(path)["max_lines_per_run"] == 5000


def test_chosen_limit_is_kept(tmp_path):
    path = legacy_config(tmp_path, max_lines_per_run=3000)
    cfg = C.load_config(path)
    assert cfg["max_lines_per_run"] == 3000
    assert cfg["config_version"] == 3
    assert not cfg.get(C.BACKFILL_PENDING_KEY)


def test_unlimited_legacy_config_gets_backfill(tmp_path):
    """이미 0 으로 두고 썼지만 옛 세대라면(0 이 5000 으로 덮여 돌던 PC) 백필은 한 번 한다."""
    path = legacy_config(tmp_path, max_lines_per_run=0)
    cfg = C.load_config(path)
    assert cfg["max_lines_per_run"] == 0
    assert cfg.get(C.BACKFILL_PENDING_KEY) is True


def test_current_config_has_no_backfill(tmp_path):
    path = legacy_config(tmp_path, max_lines_per_run=0, config_version=3)
    cfg = C.load_config(path)
    assert cfg.get(C.BACKFILL_PENDING_KEY) is None
    assert C.apply_startup_migrations(cfg, path) is False


def test_save_config_drops_internal_keys(tmp_path):
    cfg = dict(C.DEFAULT_CONFIG)
    cfg["worker_url"] = "https://x.workers.dev"
    cfg[C.BACKFILL_PENDING_KEY] = True
    cfg["_export_file"] = "/tmp/whatever.txt"
    path = C.save_config(cfg, tmp_path / "config.json")
    saved = read_json(path)
    assert C.BACKFILL_PENDING_KEY not in saved
    assert "_export_file" not in saved
    assert saved["max_lines_per_run"] == 0
    assert saved["config_version"] == 3


# --------------------------------------------------------------------------------------
# 1회 백필 — state.json 커서 비우기
# --------------------------------------------------------------------------------------
def test_startup_migration_resets_cursors_once(tmp_path):
    path = legacy_config(tmp_path)
    state_path = tmp_path / "state.json"
    write_json(
        state_path,
        {
            "version": 1,
            "rooms": {
                "로켓그로스 로켓배송 정보공유": {"room": "로켓그로스 로켓배송 정보공유", "line_count": 22892, "last_hash": "a" * 64, "total_sent": 5000},
                "뮤즈 muse ai 수익화 공유방": {"room": "뮤즈 muse ai 수익화 공유방", "line_count": 300, "last_hash": "b" * 64, "total_sent": 300},
            },
        },
    )

    cfg = C.load_config(path)
    assert C.apply_startup_migrations(cfg, path) is True

    state = read_json(state_path)
    rocket = state["rooms"]["로켓그로스 로켓배송 정보공유"]
    assert rocket["line_count"] == 0 and rocket["last_hash"] == ""
    assert rocket["total_sent"] == 5000  # 지난 기록은 남긴다
    assert state["rooms"]["뮤즈 muse ai 수익화 공유방"]["line_count"] == 0
    assert state[C.BACKFILL_STATE_KEY] == 3

    saved_cfg = read_json(path)
    assert saved_cfg["max_lines_per_run"] == 0
    assert saved_cfg["config_version"] == 3
    assert C.BACKFILL_PENDING_KEY not in saved_cfg

    # 두 번째 호출은 다시 비우지 않는다(중복 백필 방지)
    state["rooms"]["로켓그로스 로켓배송 정보공유"].update({"line_count": 123, "last_hash": "c" * 64})
    write_json(state_path, state)
    cfg2 = C.load_config(path)  # 이제 config_version 3
    cfg2[C.BACKFILL_PENDING_KEY] = True  # 표시가 다시 들어와도
    assert C.apply_startup_migrations(cfg2, path) is False
    assert read_json(state_path)["rooms"]["로켓그로스 로켓배송 정보공유"]["line_count"] == 123


def test_reset_room_cursors_keeps_other_fields():
    state = {"rooms": {"방": {"room": "방", "line_count": 10, "last_hash": "h", "total_sent": 10, "last_error": "x"}}}
    assert C.reset_room_cursors(state) == 1
    entry = state["rooms"]["방"]
    assert entry["room"] == "방" and entry["total_sent"] == 10 and entry["last_error"] == "x"
    assert C.reset_room_cursors(state) == 0


# --------------------------------------------------------------------------------------
# 무제한 업로드 — 5,000줄을 넘어도 전부
# --------------------------------------------------------------------------------------
def test_uploads_more_than_5000_lines_in_one_run(tmp_path, monkeypatch):
    fake = install_fake_requests(monkeypatch)
    use_fake_windows(monkeypatch, ["로켓그로스 로켓배송 정보공유"])
    exported = fake_export_dir(monkeypatch, rocket_lines(6000))

    cfg = dict(C.DEFAULT_CONFIG)
    cfg.update(
        {
            "worker_url": "https://x.workers.dev",
            "ingest_token": "tok",
            "room_title_keyword": "",
            "export_dir": str(tmp_path / "exports"),
            "state_file": str(tmp_path / "state.json"),
            "idle_seconds_before_capture": 0,
        }
    )
    state = C.load_state(cfg)
    sent = C.run_once(cfg, state)

    assert sent == 6000
    assert sum(len(call["lines"]) for call in fake.calls) == 6000  # 자르지 않는다
    assert [len(call["lines"]) for call in fake.calls] == [100] * 60  # chunk_size 100 씩 순차
    assert fake.calls[0]["lines"][0].endswith("정보 0")  # 가장 오래된 줄부터
    assert fake.calls[-1]["lines"][-1].endswith("정보 5999")
    assert exported["count"] == 1
    assert read_json(tmp_path / "state.json")["rooms"]["로켓그로스 로켓배송 정보공유"]["line_count"] == 6000


def test_explicit_limit_still_trims_recent_lines(tmp_path, monkeypatch):
    fake = install_fake_requests(monkeypatch)
    use_fake_windows(monkeypatch, ["로켓그로스 로켓배송 정보공유"])
    fake_export_dir(monkeypatch, rocket_lines(500))

    cfg = dict(C.DEFAULT_CONFIG)
    cfg.update(
        {
            "worker_url": "https://x.workers.dev",
            "ingest_token": "tok",
            "room_title_keyword": "",
            "export_dir": str(tmp_path / "exports"),
            "state_file": str(tmp_path / "state.json"),
            "idle_seconds_before_capture": 0,
            "max_lines_per_run": 100,
        }
    )
    sent = C.run_once(cfg, C.load_state(cfg))
    assert sent == 100
    assert fake.calls[-1]["lines"][-1].endswith("정보 499")


# --------------------------------------------------------------------------------------
# 끝까지: 옛 PC 상태에서 v1.2.7 로 올라오면 건너뛴 17,892줄까지 자동 전송
# --------------------------------------------------------------------------------------
def test_upgrade_from_legacy_pc_backfills_skipped_lines(tmp_path, monkeypatch):
    fake = install_fake_requests(monkeypatch)
    titles = ["로켓그로스 로켓배송 정보공유"]
    use_fake_windows(monkeypatch, titles)

    # 옛 PC: 방에 22,892줄이 저장돼 있고, 5,000줄 한도 때문에 뒤의 5,000줄만 올라간 상태
    all_lines = rocket_lines(22892)
    exported = fake_export_dir(monkeypatch, all_lines)
    stored_at_worker = set(all_lines[-5000:])
    fake.already_stored = set(stored_at_worker)
    write_json(
        tmp_path / "state.json",
        {
            "version": 1,
            "rooms": {
                "로켓그로스 로켓배송 정보공유": {
                    "room": "로켓그로스 로켓배송 정보공유",
                    "line_count": 22892,
                    "last_hash": C.line_hash(all_lines[-1]),
                    "total_sent": 5000,
                }
            },
        },
    )
    path = legacy_config(tmp_path)

    cfg = C.load_config(path)
    assert cfg["max_lines_per_run"] == 0
    assert C.apply_startup_migrations(cfg, path) is True

    state = C.load_state(cfg)
    sent = C.run_once(cfg, state)

    assert sent == 22892  # 한 회차에 전부
    assert sum(len(call["lines"]) for call in fake.calls) == 22892
    assert len(fake.calls) == 229  # 100줄씩 229번(마지막 92줄)
    assert fake.calls[0]["lines"][0].endswith("정보 0")
    assert exported["count"] == 1
    # 다음 회차에는 다시 올리지 않는다
    fake.calls.clear()
    assert C.run_once(cfg, C.load_state(cfg)) == 0
    assert fake.calls == []

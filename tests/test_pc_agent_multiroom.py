#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v1.1.0 다중 방 수집 검증 (pytest)

- 쉼표로 적은 방 제목 키워드 파싱
- 키워드를 비우거나 '*' 일 때 열린 채팅방 전부(메인 창 제외) 선택
- 키워드가 겹쳐도 같은 창은 한 번만, 키워드 순서대로
- worker_url 끝 '/' 정리(설정 로드·전송 URL)
- --setup 안내 문구
- 여러 방 순차 수집: 방별 room 이름·상태 분리, 한 방이 실패해도 나머지는 계속
- v1.0.x(키워드 키) state.json 을 새 키(방 제목)로 이어받기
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
def make_window(title, hwnd, process="KakaoTalk.exe", class_name="EVA_Window_Dblclk"):
    return C.WinInfo(hwnd=hwnd, title=title, class_name=class_name, pid=99, process=process, minimized=False)


def titles(windows):
    return [C.room_title_of(win) for win in windows]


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

    def post(self, url, json=None, headers=None, timeout=None):  # noqa: A002
        self.calls.append(
            {"url": url, "room": json["room"], "lines": list(json["lines"]), "headers": headers}
        )
        return FakeResponse({"ok": True, "received": len(json["lines"]), "inserted": len(json["lines"])})

    def get(self, *args, **kwargs):  # noqa: ARG002
        return FakeResponse({"ok": True})


def install_fake_requests(monkeypatch):
    fake = FakeRequests()
    monkeypatch.setitem(sys.modules, "requests", fake)
    return fake


def use_fake_windows(monkeypatch, windows):
    monkeypatch.setattr(C, "IS_WINDOWS", True)
    monkeypatch.setattr(C, "is_session_locked", lambda: False)
    monkeypatch.setattr(C, "wait_until_idle", lambda *a, **k: True)
    monkeypatch.setattr(C, "enum_windows", lambda: list(windows))
    monkeypatch.setattr(C, "list_kakao_windows", lambda: list(windows))


def fake_exporter(monkeypatch, contents):
    """창(hwnd)마다 다른 대화 파일을 만들고, 저장 횟수를 기록한다."""
    seen = []

    def _export(cfg, win, room_label=""):
        seen.append({"hwnd": win.hwnd, "room_label": room_label})
        path = Path(cfg["export_dir"]) / f"{win.hwnd}.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(contents[win.hwnd]) + "\n", encoding="utf-8")
        return path

    monkeypatch.setattr(C, "export_chat", _export)
    return seen


def base_config(tmp_path, **overrides):
    cfg = dict(C.DEFAULT_CONFIG)
    cfg.update(
        {
            "worker_url": "https://x.workers.dev/",
            "ingest_token": "tok",
            "room_title_keyword": "",
            "room_name": "",
            "export_dir": str(tmp_path / "exports"),
            "state_file": str(tmp_path / "state.json"),
            "idle_seconds_before_capture": 0,
        }
    )
    cfg.update(overrides)
    return cfg


def read_state(tmp_path):
    return json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------------------
# 키워드 파싱
# --------------------------------------------------------------------------------------
def test_parse_single_keyword():
    assert C.parse_room_keywords("피클") == ["피클"]


def test_parse_comma_separated_keywords():
    assert C.parse_room_keywords("피클, 뮤즈, AI로 돈") == ["피클", "뮤즈", "AI로 돈"]


def test_parse_trims_and_removes_duplicates():
    assert C.parse_room_keywords(" 피클 ,피클,  피클AI ,") == ["피클", "피클AI"]


def test_parse_drops_empty_and_star():
    assert C.parse_room_keywords("") == []
    assert C.parse_room_keywords(None) == []
    assert C.parse_room_keywords(" , ,") == []
    assert C.parse_room_keywords("*") == []
    assert C.parse_room_keywords("피클,*") == ["피클"]


@pytest.mark.parametrize("value", ["", "   ", "*", " * "])
def test_blank_or_star_means_all_rooms(value):
    assert C.collects_all_rooms(value) is True


@pytest.mark.parametrize("value", ["피클", "피클,뮤즈", "*피클", "피클 AI"])
def test_keyword_is_not_all_rooms(value):
    assert C.collects_all_rooms(value) is False


def test_describe_room_mode():
    assert C.describe_room_mode("") == "열려 있는 모든 채팅방"
    assert C.describe_room_mode("*") == "열려 있는 모든 채팅방"
    assert C.describe_room_mode("피클, 뮤즈") == "'피클' + '뮤즈'"


# --------------------------------------------------------------------------------------
# 창 고르기
# --------------------------------------------------------------------------------------
def test_multiple_keywords_follow_keyword_order():
    windows = [
        make_window("뮤즈 AI 연구방 (5)", 11),
        make_window("피클 AI 수익화 연구방 (120)", 12),
        make_window("AI로 돈버는 사람들", 13),
    ]
    assert titles(C.match_room_windows(windows, "피클, 뮤즈, AI로 돈")) == [
        "피클 AI 수익화 연구방",
        "뮤즈 AI 연구방",
        "AI로 돈버는 사람들",
    ]


def test_exact_title_window_comes_first():
    windows = [make_window("피클 AI 부수입 연구방", 21), make_window("피클", 22)]
    assert titles(C.match_room_windows(windows, "피클")) == ["피클", "피클 AI 부수입 연구방"]


def test_one_window_matching_two_keywords_is_collected_once():
    windows = [make_window("피클 AI 수익화 연구방", 31), make_window("피클", 32)]
    picked = C.match_room_windows(windows, "피클, 피클 AI")
    assert titles(picked) == ["피클", "피클 AI 수익화 연구방"]
    assert len({win.hwnd for win in picked}) == 2


def test_duplicate_window_entries_are_removed():
    window = make_window("피클", 41)
    same_window_again = make_window("피클 (3)", 41)
    picked = C.match_room_windows([window, same_window_again], "피클")
    assert len(picked) == 1


def test_main_window_and_other_programs_are_excluded():
    windows = [
        make_window("카카오톡", 51),
        make_window("친구", 52),
        make_window("채팅", 53),
        make_window("", 54),
        make_window("피클", 55),
        make_window("메모장", 56, process="notepad.exe"),
    ]
    assert titles(C.match_room_windows(windows, "")) == ["피클"]
    assert titles(C.match_room_windows(windows, "*")) == ["피클"]


def test_blank_keyword_collects_all_open_rooms_in_stable_order():
    windows = [make_window("뮤즈", 61), make_window("피클", 62), make_window("카카오톡", 63), make_window("AI로 돈", 64)]
    assert titles(C.match_room_windows(windows, "")) == ["AI로 돈", "뮤즈", "피클"]
    assert titles(C.match_room_windows(windows, "*")) == ["AI로 돈", "뮤즈", "피클"]


def test_unmatched_keyword_returns_nothing():
    assert C.match_room_windows([make_window("피클", 71)], "없는방") == []
    assert C.match_room_windows([], "") == []


# --------------------------------------------------------------------------------------
# worker_url 정리
# --------------------------------------------------------------------------------------
def test_normalize_worker_url_strips_trailing_slash():
    assert C.normalize_worker_url("https://a.workers.dev/") == "https://a.workers.dev"
    assert C.normalize_worker_url("  https://a.workers.dev///  ") == "https://a.workers.dev"
    assert C.normalize_worker_url("a.workers.dev/") == "https://a.workers.dev"
    assert C.normalize_worker_url("") == ""


def test_load_config_normalizes_worker_url(tmp_path):
    cfg = base_config(tmp_path, worker_url="https://a.workers.dev/")
    path = C.save_config(cfg, tmp_path / "config.json")
    loaded = C.load_config(path)
    assert loaded["worker_url"] == "https://a.workers.dev"
    assert C.validate_config(loaded) == []  # 키워드가 비어 있어도 정상(열린 방 전부 수집)


def test_validate_config_accepts_blank_keyword(tmp_path):
    problems = C.validate_config(base_config(tmp_path, room_title_keyword=""))
    assert problems == []


# --------------------------------------------------------------------------------------
# --setup 안내 문구
# --------------------------------------------------------------------------------------
def test_setup_prompts_mention_multiple_rooms_and_blank(monkeypatch, tmp_path):
    answers = iter(["https://x.workers.dev/", "tok", "", "", "10", "./exports", ""])
    prompts = []

    def fake_input(prompt=""):
        prompts.append(prompt)
        return next(answers)

    monkeypatch.setattr("builtins.input", fake_input)
    monkeypatch.setattr(C, "data_dir", lambda: tmp_path)

    cfg = C.interactive_setup({})

    text = "\n".join(prompts)
    assert "③ 방 제목 키워드 (쉼표로 여러 개 가능, 비우면 열린 채팅방 전부 수집)" in text
    assert "④ 서버에 기록할 방 이름 (비우면 각 방 제목 그대로 — 다중 방은 비워두기 권장)" in text
    assert cfg["worker_url"] == "https://x.workers.dev"
    assert cfg["room_title_keyword"] == ""
    assert cfg["room_name"] == ""
    assert cfg["github_token"] == ""  # ⑦ 자동 업데이트 토큰은 비워도 된다
    saved = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert saved["room_title_keyword"] == ""


def test_setup_never_echoes_existing_github_token(monkeypatch, tmp_path):
    """--setup 을 다시 돌릴 때 토큰이 화면·로그에 다시 찍히지 않는다(엔터면 그대로 유지)."""
    answers = iter(["https://x.workers.dev/", "tok", "", "", "10", "./exports", ""])
    prompts = []

    def fake_input(prompt=""):
        prompts.append(prompt)
        return next(answers)

    monkeypatch.setattr("builtins.input", fake_input)
    monkeypatch.setattr(C, "data_dir", lambda: tmp_path)

    cfg = C.interactive_setup({"github_token": "ghp_secret_value_123"})

    assert cfg["github_token"] == "ghp_secret_value_123"
    assert "ghp_secret_value_123" not in "\n".join(prompts)
    saved = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert saved["github_token"] == "ghp_secret_value_123"


# --------------------------------------------------------------------------------------
# 여러 방 순차 수집
# --------------------------------------------------------------------------------------
def test_run_once_collects_each_room_separately(tmp_path, monkeypatch):
    windows = [
        make_window("피클 AI 수익화 연구방 (9)", 101),
        make_window("뮤즈 AI 연구방", 102),
        make_window("AI로 돈버는 사람들", 103),
    ]
    use_fake_windows(monkeypatch, windows)
    fake = install_fake_requests(monkeypatch)
    contents = {
        101: ["피클 1", "피클 2", "피클 3"],
        102: ["뮤즈 1"],
        103: ["AI로 돈 1", "AI로 돈 2"],
    }
    seen = fake_exporter(monkeypatch, contents)
    cfg = base_config(tmp_path, room_title_keyword="피클, 뮤즈, AI로 돈")

    state = C.load_state(cfg)
    total = C.run_once(cfg, state)

    assert total == 6
    # 보낸 순서 = 키워드 순서, 방 이름 = 창 제목 그대로
    assert [call["room"] for call in fake.calls] == ["피클 AI 수익화 연구방", "뮤즈 AI 연구방", "AI로 돈버는 사람들"]
    assert [len(call["lines"]) for call in fake.calls] == [3, 1, 2]
    # worker_url 끝 '/' 때문에 주소가 '//ingest' 가 되지 않는다
    assert {call["url"] for call in fake.calls} == {"https://x.workers.dev/ingest"}
    # 방마다 다른 파일로 저장(서로 덮어쓰지 않음)
    assert [item["hwnd"] for item in seen] == [101, 102, 103]
    assert [item["room_label"] for item in seen] == ["피클 AI 수익화 연구방", "뮤즈 AI 연구방", "AI로 돈버는 사람들"]

    saved = read_state(tmp_path)
    assert set(saved["rooms"]) == {"피클 AI 수익화 연구방", "뮤즈 AI 연구방", "AI로 돈버는 사람들"}
    assert saved["rooms"]["피클 AI 수익화 연구방"]["line_count"] == 3
    assert saved["rooms"]["AI로 돈버는 사람들"]["total_sent"] == 2


def test_second_run_only_sends_new_lines_per_room(tmp_path, monkeypatch):
    windows = [make_window("피클", 111), make_window("뮤즈", 112)]
    use_fake_windows(monkeypatch, windows)
    fake = install_fake_requests(monkeypatch)
    contents = {111: ["피클 1", "피클 2"], 112: ["뮤즈 1"]}
    fake_exporter(monkeypatch, contents)
    cfg = base_config(tmp_path, room_title_keyword="피클, 뮤즈")

    state = C.load_state(cfg)
    C.run_once(cfg, state)
    fake.calls.clear()

    contents[111].append("피클 3")
    total = C.run_once(cfg, state)

    assert total == 1
    assert [(call["room"], call["lines"]) for call in fake.calls] == [("피클", ["피클 3"])]


def test_blank_keyword_collects_every_open_room(tmp_path, monkeypatch):
    windows = [make_window("피클", 121), make_window("뮤즈", 122), make_window("카카오톡", 123)]
    use_fake_windows(monkeypatch, windows)
    fake = install_fake_requests(monkeypatch)
    fake_exporter(monkeypatch, {121: ["피클 1"], 122: ["뮤즈 1"], 123: ["메인창이면 안 됨"]})
    cfg = base_config(tmp_path, room_title_keyword="")

    state = C.load_state(cfg)
    C.run_once(cfg, state)

    assert sorted(call["room"] for call in fake.calls) == ["뮤즈", "피클"]


def test_one_failing_room_does_not_stop_the_others(tmp_path, monkeypatch):
    windows = [make_window("피클", 131), make_window("뮤즈", 132)]
    use_fake_windows(monkeypatch, windows)
    fake = install_fake_requests(monkeypatch)

    def broken_export(cfg, win, room_label=""):
        if win.hwnd == 131:
            raise TimeoutError("'대화 내용 저장' 대화상자가 뜨지 않았습니다")
        path = Path(cfg["export_dir"]) / "muse.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("뮤즈 1\n뮤즈 2\n", encoding="utf-8")
        return path

    monkeypatch.setattr(C, "export_chat", broken_export)
    cfg = base_config(tmp_path, room_title_keyword="피클, 뮤즈")

    state = C.load_state(cfg)
    total = C.run_once(cfg, state)

    assert total == 2
    assert [call["room"] for call in fake.calls] == ["뮤즈"]
    saved = read_state(tmp_path)
    assert saved["rooms"]["뮤즈"]["line_count"] == 2
    assert "대화상자" in saved["rooms"]["피클"]["last_error"]
    assert "line_count" not in saved["rooms"]["피클"]


def test_all_rooms_failing_raises(tmp_path, monkeypatch):
    windows = [make_window("피클", 141), make_window("뮤즈", 142)]
    use_fake_windows(monkeypatch, windows)
    install_fake_requests(monkeypatch)

    def always_broken(cfg, win, room_label=""):
        raise TimeoutError("실패")

    monkeypatch.setattr(C, "export_chat", always_broken)
    cfg = base_config(tmp_path, room_title_keyword="피클, 뮤즈")
    state = C.load_state(cfg)

    with pytest.raises(RuntimeError):
        C.run_once(cfg, state)


def test_room_name_is_split_per_room_when_multiple(tmp_path, monkeypatch):
    windows = [make_window("피클", 151), make_window("뮤즈", 152)]
    use_fake_windows(monkeypatch, windows)
    fake = install_fake_requests(monkeypatch)
    fake_exporter(monkeypatch, {151: ["피클 1"], 152: ["뮤즈 1"]})
    cfg = base_config(tmp_path, room_title_keyword="피클, 뮤즈", room_name="내방")

    state = C.load_state(cfg)
    C.run_once(cfg, state)

    assert sorted(call["room"] for call in fake.calls) == ["내방 / 뮤즈", "내방 / 피클"]


def test_single_room_keeps_room_name_setting(tmp_path, monkeypatch):
    windows = [make_window("피클", 161)]
    use_fake_windows(monkeypatch, windows)
    fake = install_fake_requests(monkeypatch)
    fake_exporter(monkeypatch, {161: ["피클 1"]})
    cfg = base_config(tmp_path, room_title_keyword="피클", room_name="내방")

    state = C.load_state(cfg)
    C.run_once(cfg, state)

    assert [call["room"] for call in fake.calls] == ["내방"]


def test_no_matching_window_sends_nothing(tmp_path, monkeypatch):
    use_fake_windows(monkeypatch, [make_window("피클", 171)])
    fake = install_fake_requests(monkeypatch)
    cfg = base_config(tmp_path, room_title_keyword="없는방")

    state = C.load_state(cfg)
    assert C.run_once(cfg, state) is None
    assert fake.calls == []


# --------------------------------------------------------------------------------------
# v1.0.x state.json 이어받기
# --------------------------------------------------------------------------------------
def test_legacy_keyword_state_is_adopted(tmp_path, monkeypatch):
    windows = [make_window("피클 AI 수익화 연구방 (3)", 181)]
    use_fake_windows(monkeypatch, windows)
    fake = install_fake_requests(monkeypatch)
    fake_exporter(monkeypatch, {181: ["줄 1", "줄 2", "줄 3"]})
    cfg = base_config(tmp_path, room_title_keyword="피클")

    # v1.0.x 는 방 키워드를 키로 썼고, 이미 두 줄까지 보낸 상태
    legacy_state = {
        "version": 1,
        "rooms": {
            "피클": {
                "room": "피클 AI 수익화 연구방",
                "line_count": 2,
                "last_hash": C.line_hash("줄 2"),
                "total_sent": 2,
            }
        },
    }
    (tmp_path / "state.json").write_text(json.dumps(legacy_state, ensure_ascii=False), encoding="utf-8")

    state = C.load_state(cfg)
    total = C.run_once(cfg, state)

    assert total == 1  # 이어서 새 줄 하나만
    assert [call["lines"] for call in fake.calls] == [["줄 3"]]
    saved = read_state(tmp_path)
    assert "피클" not in saved["rooms"]
    assert saved["rooms"]["피클 AI 수익화 연구방"]["total_sent"] == 3


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    raise SystemExit(pytest.main([__file__, "-q"]))

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""collector.py 의 Windows 비의존 로직(설정·상태·줄 비교·파일 읽기) 검증."""
import json
import os
import sys
import tempfile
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


# --- safe_filename
check("safe_filename 특수문자 치환", C.safe_filename('서충주/신도시:*?"<>|') == "서충주_신도시", C.safe_filename('서충주/신도시:*?"<>|'))
check("safe_filename 빈 값 → chat", C.safe_filename("   ") == "chat", C.safe_filename("   "))
check("safe_filename 길이 제한", len(C.safe_filename("가" * 100)) == 40)

# --- normalize_worker_url
check("URL 뒤 슬래시 제거", C.normalize_worker_url("https://a.workers.dev/") == "https://a.workers.dev")
check("URL 스킴 자동 보충", C.normalize_worker_url("a.workers.dev") == "https://a.workers.dev")

# --- clean_room_title
check("창 제목 안읽음 숫자 제거", C.clean_room_title("서충주 신도시 (3)") == "서충주 신도시", C.clean_room_title("서충주 신도시 (3)"))
check("창 제목 - 카카오톡 제거", C.clean_room_title("서충주 - 카카오톡") == "서충주", C.clean_room_title("서충주 - 카카오톡"))

# --- read_lines (인코딩 3종)
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    body = "2026-12-09 10:00:00, 김지훈 : 안녕하세요\r\n2026-12-09 10:01:00, 이웃 : 네\r\n\r\n"
    for enc, label in (("utf-8-sig", "UTF-8 BOM"), ("utf-8", "UTF-8"), ("cp949", "CP949")):
        p = tmp / f"t-{enc}.txt"
        p.write_bytes(body.encode(enc))
        lines = C.read_lines(p)
        check(f"read_lines {label} → 2줄, 끝 빈 줄 제거", lines == ["2026-12-09 10:00:00, 김지훈 : 안녕하세요", "2026-12-09 10:01:00, 이웃 : 네"], lines)

# --- pick_new_lines
lines = [f"줄 {i}" for i in range(10)]
first, why = C.pick_new_lines(lines, {})
check("첫 수집은 전체", first == lines and why == "첫 수집", why)

st = {"line_count": 10, "last_hash": C.line_hash("줄 9")}
same, why = C.pick_new_lines(lines, st)
check("새 줄 없음", same == [] and "없음" in why, why)

lines2 = lines + ["줄 10", "줄 11"]
new, why = C.pick_new_lines(lines2, st)
check("이어서 2줄", new == ["줄 10", "줄 11"] and why == "이어서", (new, why))

# 파일 앞부분이 잘린 경우: 앵커를 뒤에서 찾는다
truncated = lines[5:] + ["줄 10"]
new, why = C.pick_new_lines(truncated, st)
check("앞부분 잘림 → 지점 재탐색", new == ["줄 10"] and why == "지점 재탐색", (new, why))

# 앵커를 못 찾으면 전체 재전송
new, why = C.pick_new_lines(["전혀", "다른", "대화"], st)
check("앵커 없음 → 전체 재전송", new == ["전혀", "다른", "대화"], why)

# v1.2.5: 저장 창이 2000줄 너머로 밀려도 지점을 찾아 새 줄만 보낸다(대화 전체 재전송 방지)
long_lines = [f"긴 줄 {i}" for i in range(5000)]
long_state = {"line_count": len(long_lines), "last_hash": C.line_hash(long_lines[-1])}
shifted = long_lines[2500:] + ["새로 온 줄"]
new, why = C.pick_new_lines(shifted, long_state)
check("2000줄 넘게 밀린 창 → 지점 재탐색으로 새 줄 1개만", new == ["새로 온 줄"] and why == "지점 재탐색", (len(new), why))
# 목록으로 적은 제외 키워드도 문자열과 같이 동작한다(v1.2.5)
check("키워드 목록 표기 허용", C.parse_room_keywords(["오정연", "나와의 채팅"]) == ["오정연", "나와의 채팅"], C.parse_room_keywords(["오정연", "나와의 채팅"]))
check("목록 제외 키워드로 방 제외", C.is_excluded_room("오정연(충일 97)", ["오정연"]) is True, C.is_excluded_room("오정연(충일 97)", ["오정연"]))

# --- 설정·상태 파일
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    cfg = dict(C.DEFAULT_CONFIG)
    cfg.update(
        {
            "worker_url": "https://x.workers.dev/",
            "ingest_token": "tok",
            "room_title_keyword": "서충주",
            "export_dir": str(tmp / "exports"),
            "state_file": str(tmp / "state.json"),
        }
    )
    check("validate_config 정상 통과", C.validate_config(cfg) == [], C.validate_config(cfg))
    bad = dict(cfg, ingest_token="")
    check("validate_config 토큰 없음 감지", any("ingest_token" in p for p in C.validate_config(bad)))

    path = C.save_config(cfg, tmp / "config.json")
    loaded = C.load_config(path)
    check("config 저장·읽기 왕복", loaded["room_title_keyword"] == "서충주" and loaded["interval_minutes"] == 10)

    # v1.2.5: 목록으로 적은 키워드도 불러올 때 쉼표 문자열로 바뀐다
    listed = json.loads(path.read_text(encoding="utf-8"))
    listed["exclude_room_keywords"] = ["오정연", "나와의 채팅"]
    listed_path = tmp / "config-list.json"
    listed_path.write_text(json.dumps(listed, ensure_ascii=False), encoding="utf-8")
    loaded_list = C.load_config(listed_path)
    check(
        "config 목록 키워드 → 쉼표 문자열",
        loaded_list["exclude_room_keywords"] == "오정연,나와의 채팅" and C.is_excluded_room("오정연(충일 97)", loaded_list["exclude_room_keywords"]),
        loaded_list["exclude_room_keywords"],
    )

    state = C.load_state(loaded)
    state["rooms"]["서충주"] = {"line_count": 3, "last_hash": "abc", "total_sent": 3}
    C.save_state(loaded, state)
    again = C.load_state(loaded)
    check("state 저장·읽기 왕복", again["rooms"]["서충주"]["line_count"] == 3)
    check("state 임시 파일 남지 않음", not (tmp / "state.tmp").exists())

# --- 줄 해시(64자 hex, 같은 줄 같은 값)
check("line_hash 형식", len(C.line_hash("가")) == 64 and C.line_hash("가") == C.line_hash("가"))

# --- v1.2.7: 한 회차 5,000줄 제한 해제 · config_version 2→3 1회 백필 (상세본: tests/test_pc_agent_backfill.py)
check("기본 한도가 무제한(0)", C.DEFAULT_CONFIG["max_lines_per_run"] == 0, C.DEFAULT_CONFIG["max_lines_per_run"])
check("설정 세대 3", C.CONFIG_VERSION == 3, C.CONFIG_VERSION)
check("0 은 5000 으로 덮어쓰지 않는다", C.max_lines_setting(0) == 0 and C.max_lines_setting(5000) == 5000, (C.max_lines_setting(0), C.max_lines_setting(5000)))
check("0 이하·잘못된 값은 무제한", C.max_lines_setting(-3) == 0 and C.max_lines_setting("abc") == 0, (C.max_lines_setting(-3), C.max_lines_setting("abc")))

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    legacy_path = tmp / "config.json"
    legacy_path.write_text(
        json.dumps(
            {
                "worker_url": "https://x.workers.dev",
                "ingest_token": "tok",
                "export_dir": str(tmp / "exports"),
                "state_file": str(tmp / "state.json"),
                "max_lines_per_run": 5000,
                "config_version": 2,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (tmp / "state.json").write_text(
        json.dumps({"version": 1, "rooms": {"로켓그로스": {"room": "로켓그로스", "line_count": 22892, "last_hash": "a" * 64}}}, ensure_ascii=False),
        encoding="utf-8",
    )
    legacy = C.load_config(legacy_path)
    check("옛 설정(5000·2) 승계 → 무제한·3", legacy["max_lines_per_run"] == 0 and legacy["config_version"] == 3, (legacy["max_lines_per_run"], legacy["config_version"]))
    check("승계 시 1회 백필 표시", legacy.get(C.BACKFILL_PENDING_KEY) is True, legacy.get(C.BACKFILL_PENDING_KEY))
    check("백필: 커서를 비움", C.apply_startup_migrations(legacy, legacy_path) is True)
    after = json.loads((tmp / "state.json").read_text(encoding="utf-8"))
    check("백필: state 커서 0·완료 세대 기록", after["rooms"]["로켓그로스"]["line_count"] == 0 and after[C.BACKFILL_STATE_KEY] == 3, after)
    saved_cfg = json.loads(legacy_path.read_text(encoding="utf-8"))
    check("백필: config.json 에 0·3 저장", saved_cfg["max_lines_per_run"] == 0 and saved_cfg["config_version"] == 3, (saved_cfg["max_lines_per_run"], saved_cfg["config_version"]))
    check("백필: 내부 표시는 파일에 안 씀", C.BACKFILL_PENDING_KEY not in saved_cfg, list(saved_cfg)[-3:])
    after["rooms"]["로켓그로스"]["line_count"] = 7
    (tmp / "state.json").write_text(json.dumps(after, ensure_ascii=False), encoding="utf-8")
    twice = C.load_config(legacy_path)
    twice[C.BACKFILL_PENDING_KEY] = True
    check("백필은 두 번 하지 않음", C.apply_startup_migrations(twice, legacy_path) is False and C.load_state(twice)["rooms"]["로켓그로스"]["line_count"] == 7)
    chosen = tmp / "chosen.json"
    chosen.write_text(json.dumps({"worker_url": "https://x.workers.dev", "ingest_token": "tok", "max_lines_per_run": 3000, "config_version": 2}, ensure_ascii=False), encoding="utf-8")
    chosen_cfg = C.load_config(chosen)
    check("직접 정한 한도(3000)는 그대로", chosen_cfg["max_lines_per_run"] == 3000 and not chosen_cfg.get(C.BACKFILL_PENDING_KEY), chosen_cfg["max_lines_per_run"])

# --- --help 동작
try:
    C.main(["--help"])
    helped = True
except SystemExit as exc:
    helped = exc.code == 0
check("--help 정상 종료", helped)

ok = sum(1 for _, good, _ in results if good)
for name, good, detail in results:
    print(("[PASS] " if good else "[FAIL] ") + name)
    if not good:
        print("        detail:", detail)
print(f"\n{ok}/{len(results)} 통과")
sys.exit(0 if ok == len(results) else 1)

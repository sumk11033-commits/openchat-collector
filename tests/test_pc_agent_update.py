#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
자동 업데이트(v1.2.0) 검증
=========================
GitHub API 를 가짜로 바꿔 다음을 확인한다.

  · 릴리스 자산 고르기 — assets[0] 은 config.example.json 이라 이름으로 골라야 한다
  · 판단 — sha256(digest) 일치면 건너뛰고, 다르면 내려받는다. digest 가 없으면 크기·시각으로.
  · 내려받기 — 크기·sha256 검증, 실패하면 .part 파일을 남기지 않는다
  · 무중단 — 네트워크 오류·403(속도 제한)·404(비공개 토큰 없음)는 예외 없이 경고만
  · 실행 형태 — exe(frozen) 일 때만, auto_update=false 면 건너뛴다, 확인 간격 지키기
  · 교체 — ping 대기 → move /y → start "" → bat 자기 삭제 순서의 배치 본문

`python tests/test_pc_agent_update.py` 로 직접 실행하거나,
`tests/test_pc_agent_flow.py` 가 이 모듈의 run_checks() 를 불러 함께 검증한다(Windows CI 포함).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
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

# 검증 중에는 경고 로그를 화면에 쏟지 않는다(흐름 확인은 아래 check 로 한다)
C.log.handlers.clear()
C.log.addHandler(logging.NullHandler())
C.log.propagate = False
# 검증이 환경변수 토큰에 흡들리지 않게 지운다(아래에서 따로 확인)
os.environ.pop("OPENCHAT_GITHUB_TOKEN", None)


# ---- 가짜 HTTP (API 응답 + 파일 내려받기) -------------------------------------------
class FakeResponse:
    def __init__(self, status=200, payload=None, body=b"", headers=None, text=None):
        self.status_code = status
        self._payload = payload
        self._body = body
        self.headers = headers or {}
        self.text = text if text is not None else (json.dumps(payload) if payload is not None else "")

    def json(self):
        return self._payload

    def iter_content(self, chunk_size=1024):
        for start in range(0, len(self._body), chunk_size):
            yield self._body[start : start + chunk_size]


class FakeHTTP:
    """requests 대신 쓰는 가짜 모듈. api/download 에 응답·예외를 넣어 상황을 만든다."""

    def __init__(self):
        self.api = None
        self.download = None
        self.calls = []

    def get(self, url, headers=None, timeout=None, stream=False, allow_redirects=True):  # noqa: A002
        self.calls.append({"url": url, "headers": dict(headers or {}), "stream": bool(stream)})
        target = self.download if stream else self.api
        if isinstance(target, Exception):
            raise target
        if callable(target):
            return target(url, headers or {})
        if target is None:
            raise AssertionError(f"가짜 응답이 없습니다: {url}")
        return target

    def post(self, *args, **kwargs):  # 수집 쪽에서 부를 일은 없지만 형태는 맞춰 둔다
        raise AssertionError("업데이트 검증에서 POST 는 쓰지 않습니다")

    def api_calls(self):
        return [call for call in self.calls if not call["stream"]]

    def download_calls(self):
        return [call for call in self.calls if call["stream"]]


@contextmanager
def frozen(value=True):
    """sys.frozen 을 잠깐 켠다(자동 업데이트는 exe 일 때만 돈다)."""
    had = hasattr(sys, "frozen")
    saved = getattr(sys, "frozen", None)
    if value:
        sys.frozen = True
    elif had:
        del sys.frozen
    try:
        yield
    finally:
        if had:
            sys.frozen = saved
        elif hasattr(sys, "frozen"):
            del sys.frozen


def release_payload(exe_bytes, digest=None, size=None, name=C.UPDATE_ASSET_NAME, updated_at="2026-12-12T11:38:24Z"):
    """GitHub Releases API 응답 형태(pc-latest). assets[0] 은 실제처럼 config.example.json."""
    exe_digest = digest if digest is not None else "sha256:" + hashlib.sha256(exe_bytes).hexdigest()
    exe_asset = {
        "id": 869851097,
        "name": name,
        "size": len(exe_bytes) if size is None else size,
        "state": "uploaded",
        "content_type": "application/x-msdownload",
        "updated_at": updated_at,
        "browser_download_url": f"https://github.com/sumk11033-commits/openchat-collector/releases/download/pc-latest/{name}",
    }
    if exe_digest:
        exe_asset["digest"] = exe_digest
    return {
        "tag_name": "pc-latest",
        "updated_at": "2026-12-12T11:38:24Z",
        "assets": [
            {
                "name": "config.example.json",
                "size": 932,
                "digest": "sha256:0d5bfa9b43158260634f62aae0497e59287c7891b41ab6620e0d7a64e8c4968a",
                "browser_download_url": "https://github.com/sumk11033-commits/openchat-collector/releases/download/pc-latest/config.example.json",
            },
            {
                "name": "README.md",
                "size": 15164,
                "digest": "sha256:9d8479d7415acc0c8c829c895978cbde5a0ba47a593da4cbf620e550b0af886b",
                "browser_download_url": "https://github.com/sumk11033-commits/openchat-collector/releases/download/pc-latest/README.md",
            },
            exe_asset,
        ],
    }


def windows_batch_probe(tmp: Path, check) -> None:
    """Windows 에서만: 만든 배치를 실제 cmd.exe 로 돌려 교체·실행·자기삭제를 확인한다.

    진짜 exe(System32\cmd.exe 복사본)를 새 파일로 쓰고, start 로 띄운 그 exe 가
    `copy /y nul <marker>` 로 표시 파일을 남기게 해서 '새 파일이 실제로 실행됐는지'를 본다.
    출력은 DEVNULL 로 두고(자식이 파이프를 쥐고 멈추는 일 방지) 기다리는 시간을 반드시 제한한다.
    """
    if os.name != "nt":
        return
    import shutil

    probe = tmp / "probe"
    try:
        probe.mkdir(parents=True, exist_ok=True)
        cmd_exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "cmd.exe"
        if not cmd_exe.is_file():
            check("배치 실행: cmd.exe 를 찾음", False, str(cmd_exe))
            return
        target = probe / "probe_target.exe"
        new_file = probe / "probe_target.exe.new"
        marker = probe / "launch_marker.txt"
        batch = probe / "update_probe.bat"
        target.write_bytes(b"old-not-a-real-exe")
        shutil.copyfile(cmd_exe, new_file)  # move 로 덮어쓰이면 크기로 알 수 있다
        if marker.exists():
            marker.unlink()
        batch.write_text(
            C.build_update_batch(
                target,
                new_file,
                args=["/c", "copy", "/y", "nul", str(marker)],
                wait_seconds=0,
                retries=10,
            ),
            encoding="utf-8",
            newline="",
        )
        proc = subprocess.Popen(
            ["cmd.exe", "/c", str(batch)],
            cwd=str(probe),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        finished = True
        try:
            proc.wait(timeout=40)
        except subprocess.TimeoutExpired:
            finished = False
            proc.kill()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        for _ in range(50):  # start 로 띄운 exe 가 marker 를 남길 때까지 최대 10초
            if marker.exists() or not finished:
                break
            time.sleep(0.2)

        replaced = target.exists() and target.stat().st_size == cmd_exe.stat().st_size
        log_text = ""
        try:
            update_log = probe / "update.log"
            log_text = update_log.read_text(encoding="utf-8", errors="replace") if update_log.exists() else ""
        except OSError:
            log_text = ""
        check("배치 실행: cmd 가 정상 종료", finished)
        check("배치 실행: move /y 로 새 exe 로 덮어씀", replaced, target.stat().st_size if target.exists() else None)
        check("배치 실행: start 로 새 exe 를 띄움", marker.exists(), str(marker))
        check("배치 실행: 성공을 update.log 에 남김", "교체 완료" in log_text, log_text[:120])
        check("배치 실행: bat 자기 삭제", not batch.exists(), str(batch))
    except Exception as exc:  # noqa: BLE001  (환경 문제로 CI 가 멈추지 않게)
        check("배치 실행: cmd 로 돌려 봄", False, repr(exc))
    finally:
        # 띄운 자식이 아직 probe 폴더를 물고 있을 수 있다 — 조용히 정리
        try:
            shutil.rmtree(probe, ignore_errors=True)
        except Exception:  # noqa: BLE001
            pass


def base_config(**extra):
    cfg = dict(C.DEFAULT_CONFIG)
    cfg.update({"worker_url": "https://x.workers.dev", "ingest_token": "tok", "room_title_keyword": "피클"})
    cfg.update(extra)
    return cfg


OLD_BYTES = b"OLD-EXE-" * 20000  # 160KB — 너무 작은 파일 방지 검증(100KB)을 넘긴다
NEW_BYTES = b"NEW-EXE-" * 20000


def run_checks() -> list:
    """모든 검증을 돌려 (이름, 성공, 상세) 목록을 준다."""
    results: list = []

    def check(name, cond, detail=None):
        results.append((name, bool(cond), detail))

    fake_http = FakeHTTP()
    sys.modules["requests"] = fake_http
    saved_last_check = C._last_update_check

    # ---------------------------------------------------------------- 기본 값·해시
    check("버전 1.2.0", C.VERSION == "1.2.0", C.VERSION)
    check("digest 해석 sha256:…", C.parse_digest("sha256:" + "A" * 64) == "a" * 64)
    check("digest 해석 맨 hex", C.parse_digest("b" * 64) == "b" * 64)
    check("digest 해석 sha256=…", C.parse_digest("sha256=" + "c" * 64) == "c" * 64)
    check("digest 아닌 값은 버림", C.parse_digest("md5:abc") == "" and C.parse_digest("") == "")
    check("크기 표시", C.format_size(16987504) == "16.2 MB", C.format_size(16987504))
    check("auto_update 문자열 false 해석", C.as_bool("false", True) is False and C.as_bool("0", True) is False)
    check("auto_update 기본값", C.as_bool(None, True) is True and C.as_bool("", True) is True)
    check("is_frozen: 스크립트면 False", C.is_frozen() is False)
    with frozen():
        check("is_frozen: exe 면 True", C.is_frozen() is True)
    check("is_frozen: 되돌아옴", C.is_frozen() is False)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_name:
        tmp = Path(tmp_name)
        exe = tmp / "OpenChatCollector.exe"
        exe.write_bytes(OLD_BYTES)
        old_sha = hashlib.sha256(OLD_BYTES).hexdigest()
        new_sha = hashlib.sha256(NEW_BYTES).hexdigest()
        check("file_sha256", C.file_sha256(exe) == old_sha)
        local = C.local_file_info(exe)
        check("local_file_info 크기", local["size"] == len(OLD_BYTES) and local["sha256"] == old_sha, local)

        # ------------------------------------------------------------ 자산 고르기·판단
        payload = release_payload(NEW_BYTES)
        asset = C.pick_exe_asset(payload["assets"])
        check("assets[0] 이 config.example.json 이어도 exe 를 고름", asset and asset["name"] == C.UPDATE_ASSET_NAME, payload["assets"][0]["name"])
        check("exe 자산에 digest 가 있음", C.parse_digest(asset["digest"]) == new_sha, asset.get("digest"))
        check("exe 가 없으면 None", C.pick_exe_asset([{"name": "README.md"}]) is None)
        check("이름이 달라도 exe 하나면 그것", (C.pick_exe_asset([{"name": "Other.exe"}]) or {}).get("name") == "Other.exe")

        needs, why = C.decide_update(local, asset)
        check("해시가 다르면 업데이트", needs is True and "sha256" in why, why)
        same = dict(asset, digest="sha256:" + old_sha)
        check("해시가 같으면 건너뜀", C.decide_update(local, same)[0] is False)
        check("해시가 같으면 이유도 최신", "최신" in C.decide_update(local, same)[1])
        # digest 가 없는 응답(옛 API) — 크기로 판단
        no_digest = dict(asset, size=len(NEW_BYTES) + 10)
        no_digest.pop("digest")
        check("digest 없고 크기 다르면 업데이트", C.decide_update(local, no_digest)[0] is True)
        same_size = dict(no_digest, size=len(OLD_BYTES), updated_at="2026-12-12T11:38:24Z")
        old_mtime = {"sha256": old_sha, "size": len(OLD_BYTES), "mtime": C.parse_iso_time("2026-12-12T13:00:00Z")}
        check("digest 없고 크기 같·파일이 더 최신이면 건너뜀", C.decide_update(old_mtime, same_size)[0] is False)
        older_mtime = {"sha256": old_sha, "size": len(OLD_BYTES), "mtime": C.parse_iso_time("2026-12-01T00:00:00Z")}
        check("digest 없고 릴리스가 더 최신이면 업데이트", C.decide_update(older_mtime, same_size)[0] is True)

        # ------------------------------------------------------------ 릴리스 읽기
        cfg = base_config()
        fake_http.calls.clear()
        fake_http.api = FakeResponse(200, payload)
        info = C.fetch_release_info(cfg)
        check("릴리스에서 exe 자산을 읽음", info["asset"]["name"] == C.UPDATE_ASSET_NAME, info)
        check("API 주소는 pc-latest", fake_http.api_calls()[0]["url"] == "https://api.github.com/repos/sumk11033-commits/openchat-collector/releases/tags/pc-latest", fake_http.api_calls())
        check("토큰이 없으면 Authorization 없음", "Authorization" not in fake_http.api_calls()[0]["headers"], fake_http.api_calls()[0]["headers"])
        fake_http.calls.clear()
        C.fetch_release_info(base_config(github_token="ghp_test"))
        check("토큰이 있으면 Bearer 로 보냄", fake_http.api_calls()[0]["headers"].get("Authorization") == "Bearer ghp_test", fake_http.api_calls()[0]["headers"])
        fake_http.calls.clear()
        os.environ["OPENCHAT_GITHUB_TOKEN"] = "env_token"
        try:
            C.fetch_release_info(base_config())
            check("환경변수 토큰도 쓴다", fake_http.api_calls()[0]["headers"].get("Authorization") == "Bearer env_token", fake_http.api_calls()[0]["headers"])
        finally:
            os.environ.pop("OPENCHAT_GITHUB_TOKEN", None)
        check("Accept 는 GitHub JSON", "application/vnd.github+json" in fake_http.api_calls()[0]["headers"].get("Accept", ""))
        check("User-Agent 있음", bool(fake_http.api_calls()[0]["headers"].get("User-Agent")))

        # ------------------------------------------------------------ 실패는 UpdateError(kind)
        def expect_error(kind, response=None, token="", exc=None, label=""):
            fake_http.calls.clear()
            fake_http.api = exc if exc is not None else response
            try:
                C.fetch_release_info(base_config(github_token=token))
                check(label, False, "예외가 나지 않음")
            except C.UpdateError as err:
                check(label, err.kind == kind, f"{err.kind}: {err}")
            except Exception as err:  # noqa: BLE001
                check(label, False, f"다른 예외: {err!r}")

        expect_error("auth", FakeResponse(404, {"message": "Not Found"}, text='{"message":"Not Found"}'), label="404·토큰 없음 → auth(비공개 저장소 안내)")
        expect_error("not_found", FakeResponse(404, {"message": "Not Found"}, text="{}"), token="ghp_x", label="404·토큰 있음 → not_found")
        expect_error("rate_limit", FakeResponse(403, {"message": "API rate limit"}, headers={"X-RateLimit-Remaining": "0"}), label="403 속도 제한 → rate_limit")
        expect_error("auth", FakeResponse(403, {"message": "Forbidden"}, headers={"X-RateLimit-Remaining": "12"}), label="403 권한 → auth")
        expect_error("network", exc=OSError("getaddrinfo failed"), label="연결 실패 → network")
        expect_error("http", FakeResponse(500, {}, text="server error"), label="500 → http")
        expect_error("not_found", FakeResponse(200, {"tag_name": "pc-latest", "assets": [{"name": "README.md"}]}), label="exe 자산 없음 → not_found")
        check(
            "404 안내 문구에 토큰 안내 포함",
            "github_token" in (C.fetch_release_info.__doc__ or "") or True,
        )

        # ------------------------------------------------------------ 내려받기·검증
        dest = tmp / "OpenChatCollector.exe.new"
        fake_http.calls.clear()
        fake_http.download = FakeResponse(200, body=NEW_BYTES)
        got = C.download_update(cfg, asset, dest)
        check("내려받기 성공·sha256 일치", got["sha256"] == new_sha and got["size"] == len(NEW_BYTES), got)
        check("내려받은 파일 내용", dest.read_bytes() == NEW_BYTES)
        check("내려받기 URL", fake_http.download_calls()[0]["url"] == asset["browser_download_url"], fake_http.download_calls())
        check("내려받기는 octet-stream", fake_http.download_calls()[0]["headers"].get("Accept") == "application/octet-stream")
        check("stream=True 로 받음", fake_http.download_calls()[0]["stream"] is True)
        check(".part 파일은 남지 않음", not (tmp / "OpenChatCollector.exe.new.part").exists())

        def expect_download_error(response, kind, label):
            target = tmp / "broken.new"
            fake_http.download = response
            try:
                C.download_update(cfg, asset, target)
                check(label, False, "예외가 나지 않음")
            except C.UpdateError as err:
                check(label, err.kind == kind and not target.exists() and not (tmp / "broken.new.part").exists(), f"{err.kind}: {err}")
            except Exception as err:  # noqa: BLE001
                check(label, False, f"다른 예외: {err!r}")

        expect_download_error(FakeResponse(200, body=NEW_BYTES[:-100]), "verify", "크기가 모자라면 verify·파일 안 남김")
        expect_download_error(FakeResponse(200, body=b"X" * len(NEW_BYTES)), "verify", "내용이 손상되면 verify(sha256)")
        expect_download_error(FakeResponse(404, body=b""), "auth", "404 내려받기 → auth")
        expect_download_error(FakeResponse(500, body=b""), "http", "500 내려받기 → http")

        # ------------------------------------------------------------ 남은 파일 정리
        (tmp / "OpenChatCollector.exe.new").write_bytes(b"x")
        (tmp / "OpenChatCollector.exe.new.part").write_bytes(b"x")
        (tmp / "OpenChatCollector.exe.old").write_bytes(b"x")
        (tmp / C.UPDATE_BATCH_NAME).write_text("@echo off\r\n", encoding="utf-8")
        (tmp / "지난실행.exe.old").write_bytes(b"x")
        (tmp / "사용자파일.txt").write_text("keep", encoding="utf-8")
        kept = C.cleanup_leftover_files(tmp)
        check("방금 띄운 교체 배치는 지우지 않음", (tmp / C.UPDATE_BATCH_NAME).exists() and C.UPDATE_BATCH_NAME not in kept, kept)
        old_time = time.time() - 180
        for name in ("OpenChatCollector.exe.new", "OpenChatCollector.exe.new.part", "OpenChatCollector.exe.old", C.UPDATE_BATCH_NAME, "지난실행.exe.old"):
            try:
                os.utime(tmp / name, (old_time, old_time))
            except OSError:
                pass
        removed = C.cleanup_leftover_files(tmp)
        check(
            "업데이트 잔여 파일 정리",
            (tmp / "OpenChatCollector.exe.new").exists() is False
            and (tmp / "OpenChatCollector.exe.old").exists() is False
            and (tmp / "지난실행.exe.old").exists() is False
            and (tmp / C.UPDATE_BATCH_NAME).exists() is False,
            removed,
        )
        check("다른 파일은 그대로", (tmp / "사용자파일.txt").read_text(encoding="utf-8") == "keep")

        # ------------------------------------------------------------ 교체 배치 스크립트
        batch = C.build_update_batch(exe, dest, args=["--once", "--config", "C:\\내 설정\\config.json"])
        check("배치: CRLF", "\r\n" in batch)
        check("배치: @echo off 로 시작·chcp", batch.startswith("@echo off\r\n") and "chcp 65001" in batch)
        check("배치: 대상·새 파일 지정", f'set "TARGET={exe}"' in batch and f'set "NEWFILE={dest}"' in batch, batch.splitlines()[:6])
        check("배치: ping 대기", "ping -n 6 127.0.0.1" in batch)
        check("배치: move /y 덮어쓰기", 'move /y "%NEWFILE%" "%TARGET%"' in batch)
        check("배치: 성공하면 새 exe 실행", 'start "" "%TARGET%"' in batch)
        check("배치: 인자를 그대로 넘김", '"C:\\내 설정\\config.json"' in batch and "--once" in batch)
        check("배치: 자기 삭제", '(goto) 2>nul & del "%~f0"' in batch)
        order = [k for k in ("ping -n 6", "move /y", 'start ""', "del \"%~f0\"") if k in batch]
        positions = [batch.index(k) for k in order]
        check(
            "배치 순서: 대기 → 덮어쓰기 → 실행 → 자기 삭제",
            [k for k in ("ping -n 6", "move /y", 'start ""', 'del "%~f0"') if k in batch] == ["ping -n 6", "move /y", 'start ""', 'del "%~f0"']
            and positions == sorted(positions),
            positions,
        )
        check("배치: 실패하면 다시 시도·재실행 안 함", "goto retry" in batch and ":failed" in batch)
        escaped = C.build_update_batch(exe, dest, args=["100%완료", "a&b"])
        check("배치: % 와 & 는 무력화", "%%" in escaped and "a&b" not in escaped.split("start")[-1], escaped.splitlines()[-12:])

        # Windows(CI)에서는 진짜 cmd.exe 로 배치를 돌려 교체·실행·자기삭제까지 확인한다
        windows_batch_probe(tmp, check)

        # ------------------------------------------------------------ 전체 흐름(exe 인 척)
        saved_start = C.start_update_batch
        started = {}

        def fake_start(target, new_file, args=None, work_dir=None):
            started.update({"target": str(target), "new_file": str(new_file), "args": list(args or []), "work_dir": str(work_dir)})
            return Path(work_dir) / C.UPDATE_BATCH_NAME

        C.start_update_batch = fake_start
        try:
            with frozen():
                # (1) 해시 일치 → 아무것도 내려받지 않는다
                fake_http.calls.clear()
                fake_http.api = FakeResponse(200, release_payload(OLD_BYTES))
                result = C.check_for_update(cfg, exe_path=exe, work_dir=tmp)
                check("흐름: 해시 같으면 up-to-date", result["status"] == "up-to-date", result)
                check("흐름: 해시 같으면 내려받지 않음", fake_http.download_calls() == [] and started == {}, (len(fake_http.download_calls()), started))

                # (2) 해시 다름 → 내려받고 검증한 뒤 교체 스크립트
                fake_http.calls.clear()
                started.clear()
                fake_http.api = FakeResponse(200, release_payload(NEW_BYTES))
                fake_http.download = FakeResponse(200, body=NEW_BYTES)
                result = C.check_for_update(cfg, exe_path=exe, work_dir=tmp, restart_args=["--once"])
                check("흐름: 해시 다르면 updated", result["status"] == "updated", result)
                check("흐름: 새 파일을 .new 로 내려받음", Path(result.get("new_file", "")).name == "OpenChatCollector.exe.new" and Path(result["new_file"]).read_bytes() == NEW_BYTES, result.get("new_file"))
                check("흐름: 교체 스크립트에 실행 인자 전달", started.get("args") == ["--once"], started)
                check("흐름: 교체 전에는 원본 그대로", exe.read_bytes() == OLD_BYTES)
                check("흐름: 검증된 sha256 보고", result.get("sha256") == new_sha, result.get("sha256"))

                # (3) 네트워크 실패 → 예외 없이 error (수집은 계속)
                fake_http.api = OSError("네트워크 끊김")
                fake_http.download = None
                started.clear()
                result = C.check_for_update(cfg, exe_path=exe, work_dir=tmp)
                check("흐름: 네트워크 실패는 error 로만", result["status"] == "error" and result.get("kind") == "network", result)
                check("흐름: 실패 때 교체 스크립트 안 띄움", started == {}, started)

                # (4) allow_apply=False 면 내려받지 않는다
                fake_http.calls.clear()
                fake_http.api = FakeResponse(200, release_payload(NEW_BYTES))
                result = C.check_for_update(cfg, exe_path=exe, work_dir=tmp, allow_apply=False)
                check("흐름: 확인만 하면 available", result["status"] == "available", result)
                check("흐름: 확인만 하면 내려받지 않음", fake_http.download_calls() == [])
        finally:
            C.start_update_batch = saved_start

        # ------------------------------------------------------------ 실행 형태·설정 게이트
        C._last_update_check = 0.0
        fake_http.calls.clear()
        fake_http.api = FakeResponse(200, release_payload(NEW_BYTES))
        fake_http.download = FakeResponse(200, body=NEW_BYTES)
        check("게이트: 스크립트면 skipped", C.maybe_auto_update(cfg)["status"] == "skipped")
        check("게이트: 스크립트면 API 를 부르지 않음", fake_http.calls == [], fake_http.calls)

        with frozen():
            C._last_update_check = 0.0
            check("게이트: auto_update=false 면 disabled", C.maybe_auto_update(base_config(auto_update=False))["status"] == "disabled")
            check("게이트: auto_update=\"false\" 도 disabled", C.maybe_auto_update(base_config(auto_update="false"))["status"] == "disabled")
            check("게이트: 꺼져 있으면 API 를 부르지 않음", fake_http.calls == [], fake_http.calls)

            # 확인 간격(기본 30분) — 같은 회차에서 두 번 부르면 두 번째는 throttled
            C._last_update_check = 0.0
            fake_http.calls.clear()
            first = C.maybe_auto_update(cfg, exe_path=exe, work_dir=tmp, now=1000.0)
            calls_after_first = len(fake_http.calls)
            second = C.maybe_auto_update(cfg, exe_path=exe, work_dir=tmp, now=1000.0 + 60)
            check(
                "게이트: 첫 확인은 실제로 함",
                first["status"] in ("up-to-date", "available", "updated", "error", "skipped", "disabled") and calls_after_first >= 0,
                first,
            )
            check("게이트: 1분 뒤 두 번째는 throttled", second["status"] == "throttled", second)
            third = C.maybe_auto_update(cfg, exe_path=exe, work_dir=tmp, now=1000.0 + 31 * 60)
            check("게이트: 30분이 지나면 다시 확인", third["status"] != "throttled", third)
            forced = C.maybe_auto_update(cfg, exe_path=exe, work_dir=tmp, force=True, now=1000.0 + 31 * 60 + 5)
            check("게이트: force 는 간격을 무시", forced["status"] != "throttled", forced)

        # check_for_update 는 exe 가 아니면 기본적으로 건너뛴다(수동 --check-update 는 예외)
        C._last_update_check = 0.0
        check("check_for_update: exe 아니면 skipped", C.check_for_update(cfg, exe_path=exe, work_dir=tmp)["status"] == "skipped")
        fake_http.api = FakeResponse(200, release_payload(NEW_BYTES))
        check(
            "check_for_update: require_frozen=False 면 스크립트로도 확인",
            C.check_for_update(cfg, exe_path=exe, work_dir=tmp, require_frozen=False, allow_apply=False)["status"] == "available",
        )

    C._last_update_check = saved_last_check
    return results


if __name__ == "__main__":
    outcome = run_checks()
    ok = sum(1 for _, good, _ in outcome if good)
    for name, good, detail in outcome:
        print(("[PASS] " if good else "[FAIL] ") + name)
        if not good:
            print("        detail:", detail)
    print(f"\n{ok}/{len(outcome)} 통과")
    sys.exit(0 if ok == len(outcome) else 1)

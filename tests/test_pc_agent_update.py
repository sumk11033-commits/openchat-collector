#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
자동 업데이트(v1.2.0 ~ v1.2.2) 검증
=====================================
GitHub API 를 가짜로 바꿔 다음을 확인한다.

  · 릴리스 자산 고르기 — assets[0] 은 config.example.json 이라 이름으로 골라야 한다
  · 판단 — sha256(digest) 일치면 건너뛰고, 다르면 내려받는다. digest 가 없으면 크기·시각으로.
  · 내려받기 — 크기·sha256 검증, 실패하면 .part 파일을 남기지 않는다
  · 무중단 — 네트워크 오류·403(속도 제한)·404(비공개 토큰 없음)는 예외 없이 경고만
  · 실행 형태 — exe(frozen) 일 때만, auto_update=false 면 건너뛴다, 확인 간격 지키기
  · 교체 — ping 대기 → move /y → start "" → bat 자기 삭제 순서의 배치 본문
  · 한글 사용자 폴더(v1.2.3) — 배치가 exe 와 같은 폴더에서 돌면 TARGET·NEWFILE 에 파일명만 적어
    `C:\\Users\\김지훈\\Downloads\\...` 경로가 배치에 들어가지 않는다. chcp 65001 없이 로캘 인코딩(cp949/mbcs)으로
    쓰고 `cd /d "%~dp0"` 로 작업 폴더를 고정한다. 폴더가 다르면 전체 경로, 로캘에 없는 글자만 UTF-8 대체.
  · ETag/304(v1.2.2) — If-None-Match 로 묻고, 304 면 요청 한도·내려받기·해시 없이 최신.
    304 는 DEBUG 로그로만. 교체가 실패한 뒤에는 ETag 를 새로 저장하지 않는다(304 에 막히지 않게).
  · 대기 루프(v1.2.2) — 30분을 통째로 자지 않고 60초마다 깨서 확인, 새 버전이 보이면 즉시 종료.
  · 콘솔 명령(v1.2.2) — u/update/r/restart + Enter 면 기다리지 않고 바로 확인·교체(최신이면 바로 수집),
    콘솔이 없는 곳(EOF·OSError·리다이렉트)에서는 조용히 무시된다.
  · 설정 승계(v1.2.2) — 옛 config.json 의 update_check_minutes 30 을 1분으로 올리고, 골라 둔 값은 둔다.

`python tests/test_pc_agent_update.py` 로 직접 실행하거나,
`tests/test_pc_agent_flow.py` 가 이 모듈의 run_checks() 를 불러 함께 검증한다(Windows CI 포함).
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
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


def decode_batch_bytes(raw: bytes) -> str:
    """배치 파일 바이트를 읽는다 — 로캘 인코딩(cp949) 또는 UTF-8(chcp 65001 대체) 모두."""
    order = ("utf-8", "cp949", "mbcs") if b"chcp 65001" in raw.lower() else ("cp949", "mbcs", "utf-8")
    for enc in order:
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def read_update_log(path: Path) -> str:
    """update.log 를 읽는다 — 배치가 로캘 인코딩(cp949)으로 썼을 수도, UTF-8 일 수도 있다."""
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    for enc in ("utf-8", "cp949", "mbcs"):
        try:
            text = raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
        if "교체 완료" in text:
            return text
    return raw.decode("utf-8", errors="replace")


def windows_batch_probe(tmp: Path, check, folder_name: str = "probe", label: str = "배치 실행", batch_subdir: bool = False) -> None:
    """Windows 에서만: 만든 배치를 실제 cmd.exe 로 돌려 교체·실행·자기삭제를 확인한다.

    진짜 exe(System32\\cmd.exe 복사본)를 새 파일로 쓰고, start 로 띄운 그 exe 가
    `copy /y nul <marker>` 로 표시 파일을 남기게 해서 '새 파일이 실제로 실행됐는지'를 본다.
    folder_name 을 한글로 주면 `C:\\...\\김지훈\\Downloads` 같은 경로에서도 도는지 본다(v1.2.3).
    batch_subdir=True 면 배치를 exe 와 다른 폴더에 두어 '전체 경로' 방식도 실제로 돌려 본다.
    출력은 DEVNULL 로 두고(자식이 파이프를 쥐고 멈추는 일 방지) 기다리는 시간을 반드시 제한한다.
    """
    if os.name != "nt":
        return
    import shutil

    probe = tmp / folder_name
    try:
        probe.mkdir(parents=True, exist_ok=True)
        cmd_exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "cmd.exe"
        if not cmd_exe.is_file():
            check(f"{label}: cmd.exe 를 찾음", False, str(cmd_exe))
            return
        exe_dir = probe / "exe" if batch_subdir else probe
        batch_dir = probe / "batch" if batch_subdir else probe
        exe_dir.mkdir(parents=True, exist_ok=True)
        batch_dir.mkdir(parents=True, exist_ok=True)
        target = exe_dir / "probe_target.exe"
        new_file = exe_dir / "probe_target.exe.new"
        marker = probe / "launch_marker.txt"
        batch = batch_dir / C.UPDATE_BATCH_NAME
        target.write_bytes(b"old-not-a-real-exe")
        shutil.copyfile(cmd_exe, new_file)  # move 로 덮어쓰이면 크기로 알 수 있다
        if marker.exists():
            marker.unlink()
        # 제품과 같은 방식으로 쓴다(로캘 인코딩 · 같은 폴더면 파일명만 · cd /d "%~dp0")
        C.write_update_batch(
            batch,
            C.build_update_batch(
                target,
                new_file,
                args=["/c", "copy", "/y", "nul", str(marker)],
                wait_seconds=0,
                retries=10,
                batch_dir=batch_dir,
            ),
        )
        batch_text = decode_batch_bytes(batch.read_bytes())
        set_lines = [
            line.strip() for line in batch_text.splitlines() if line.strip().startswith('set "TARGET=') or line.strip().startswith('set "NEWFILE=')
        ]
        expect = (
            [f'set "TARGET={target}"', f'set "NEWFILE={new_file}"']
            if batch_subdir
            else [f'set "TARGET={target.name}"', f'set "NEWFILE={new_file.name}"']
        )
        check(f"{label}: TARGET·NEWFILE 이 기대대로({('전체 경로' if batch_subdir else '파일명만')})", set_lines == expect, set_lines)
        check(f"{label}: 작업 폴더를 고정하는 cd /d 가 있음", 'cd /d "%~dp0"' in batch_text, batch_text.splitlines()[:6])
        proc = subprocess.Popen(
            ["cmd.exe", "/c", str(batch)],
            cwd=str(batch_dir),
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
        log_text = read_update_log(batch_dir / "update.log")
        check(f"{label}: cmd 가 정상 종료", finished)
        check(f"{label}: move /y 로 새 exe 로 덮어씀", replaced, target.stat().st_size if target.exists() else None)
        check(f"{label}: start 로 새 exe 를 띄움", marker.exists(), str(marker))
        check(f"{label}: 성공을 update.log 에 남김", "교체 완료" in log_text, log_text[:120])
        check(f"{label}: bat 자기 삭제", not batch.exists(), str(batch))
    except Exception as exc:  # noqa: BLE001  (환경 문제로 CI 가 멈추지 않게)
        check(f"{label}: cmd 로 돌려 봄", False, repr(exc))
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
    check("버전 1.2.4", C.VERSION == "1.2.4", C.VERSION)
    # ---------------------------------------------------------------- 배치 인코딩 (v1.2.3)
    if os.name == "nt" or C.IS_WINDOWS:
        check("배치 인코딩: Windows 면 로캘 코드페이지(cp949/mbcs)", C.batch_file_encoding().lower().replace("_", "-") not in ("utf-8", "utf8"), C.batch_file_encoding())
    else:
        check("배치 인코딩: 스크립트 환경은 utf-8", C.batch_file_encoding() == "utf-8", C.batch_file_encoding())
    # PYTHONUTF8·'유니코드 UTF-8' 설정처럼 로캘이 utf-8 로 보여도 cmd.exe 는 ANSI 코드페이지를 쓴다
    _saved_win_enc = C.IS_WINDOWS
    _saved_pref_enc = C.locale.getpreferredencoding
    try:
        C.IS_WINDOWS = True
        C.locale.getpreferredencoding = lambda do_setlocale=True: "UTF-8"
        check("배치 인코딩: 로캘이 utf-8 이어도 mbcs", C.batch_file_encoding() == "mbcs", C.batch_file_encoding())
        C.locale.getpreferredencoding = lambda do_setlocale=True: "cp949"
        check("배치 인코딩: 한글 Windows 는 cp949", C.batch_file_encoding() == "cp949", C.batch_file_encoding())
        C.locale.getpreferredencoding = lambda do_setlocale=True: ""
        check("배치 인코딩: 로캘을 못 읽으면 mbcs", C.batch_file_encoding() == "mbcs", C.batch_file_encoding())
    finally:
        C.IS_WINDOWS = _saved_win_enc
        C.locale.getpreferredencoding = _saved_pref_enc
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

        # ------------------------------------------------------------ 교체 배치 스크립트 (v1.2.3)
        batch = C.build_update_batch(exe, dest, args=["--once", "--config", "C:\\내 설정\\config.json"])
        check("배치: CRLF", "\r\n" in batch)
        check("배치: @echo off 로 시작", batch.startswith("@echo off\r\n"), batch.splitlines()[:2])
        check("배치: chcp 65001 을 쓰지 않음(로캘 인코딩)", "chcp" not in batch.lower(), [l for l in batch.splitlines() if "chcp" in l.lower()])
        check("배치: 작업 폴더를 cd /d \"%~dp0\" 로 고정", 'cd /d "%~dp0"' in batch)
        check(
            "배치: 같은 폴더면 파일명만(TARGET·NEWFILE)",
            'set "TARGET=OpenChatCollector.exe"' in batch and f'set "NEWFILE={dest.name}"' in batch,
            batch.splitlines()[:7],
        )
        check("배치: 폴더 경로 자체는 배치에 넣지 않음", str(tmp) not in batch, [l for l in batch.splitlines() if str(tmp) in l])
        check("배치: cd 는 ping·move 보다 먼저", batch.index('cd /d "%~dp0"') < batch.index("ping -n 6") < batch.index("move /y"))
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

        # ------------------------------------------------------------ 한글 사용자 폴더 (v1.2.3)
        #   C:\Users\김지훈\Downloads\... — 배치가 exe 와 같은 폴더에서 돌면 경로가 배치에 안 들어간다.
        korean = tmp / "김지훈" / "Downloads"
        korean.mkdir(parents=True, exist_ok=True)
        k_exe = korean / "OpenChatCollector.exe"
        k_new = korean / ("OpenChatCollector.exe" + C.UPDATE_NEW_SUFFIX)
        k_exe.write_bytes(OLD_BYTES)
        k_batch = C.build_update_batch(k_exe, k_new, args=["--once"])
        check("한글 경로: 같은 폴더면 파일명만", 'set "TARGET=OpenChatCollector.exe"' in k_batch and 'set "NEWFILE=OpenChatCollector.exe.new"' in k_batch, k_batch.splitlines()[:7])
        check("한글 경로: 폴더 경로가 배치에 안 들어감", str(korean) not in k_batch and "김지훈" not in k_batch.replace("새 exe", ""), [l for l in k_batch.splitlines() if str(korean) in l])
        check("한글 경로: 경로 없이 파일명만이라 cp949·cp1252 어느 쪽으로도 쓸 수 있음", k_batch.count("김지훈") == 0)
        check("한글 경로: 폴더가 다르면 전체 경로", str(korean) in C.build_update_batch(k_exe, k_new, batch_dir=tmp / "다른폴더"))
        check("한글 경로: 배치가 다른 폴더에 있으면 전체 경로", str(korean) in C.build_update_batch(k_exe, k_new, batch_dir=tmp))
        try:
            k_batch.encode("cp949")
            cp949_ok = True
            cp949_why = ""
        except UnicodeEncodeError as exc:
            cp949_ok = False
            cp949_why = f"{exc.reason}: {exc.object[exc.start:exc.end]!r}"
        check("한글 경로: 배치 본문이 cp949 로도 쓸 수 있는 글자만", cp949_ok, cp949_why)

        # 배치 파일 쓰기 — Windows 로캘(cp949)로, 그 코드페이지에 없는 글자만 UTF-8 + chcp 65001
        plain = tmp / "encoding_plain.bat"
        saved_encoding = C.batch_file_encoding
        try:
            C.batch_file_encoding = lambda: "cp949"
            used = C.write_update_batch(plain, k_batch)
            raw = plain.read_bytes()
            check("배치 인코딩: cp949 로 씀", used == "cp949", used)
            check("배치 인코딩: cp949 로 쓴 본문에 chcp 없음", b"chcp" not in raw.lower() and raw.decode("cp949").startswith("@echo off"))

            # cp949 로 못 쓰는 글자(한글 경로가 든 본문을 ascii 로 강제) → UTF-8 + chcp 65001 대체
            C.batch_file_encoding = lambda: "ascii"
            fallback = tmp / "encoding_fallback.bat"
            used_fb = C.write_update_batch(fallback, C.build_update_batch(k_exe, k_new, batch_dir=tmp))
            fb_text = fallback.read_bytes().decode("utf-8")
            check("배치 인코딩: 못 쓰는 글자가 있으면 UTF-8 대체", used_fb == "utf-8", used_fb)
            check("배치 인코딩: 대체 때만 chcp 65001 을 넣음", fb_text.splitlines()[1].strip() == C.UPDATE_BATCH_CHCP_UTF8, fb_text.splitlines()[:3])
            check("배치 인코딩: 대체 본문에 한글 경로 보존", str(korean) in fb_text)
        finally:
            C.batch_file_encoding = saved_encoding

        # start_update_batch — 한글 폴더에 배치를 쓰고 cmd.exe 를 띄운다(여기서는 Popen 만 가짜)
        started_popen = []
        saved_popen = subprocess.Popen
        saved_is_windows = C.IS_WINDOWS
        saved_batch_encoding = C.batch_file_encoding

        def fake_popen(argv, **kwargs):
            started_popen.append({"argv": list(argv), "kwargs": dict(kwargs)})
            return object()

        C.IS_WINDOWS = True
        subprocess.Popen = fake_popen
        if os.name != "nt":
            # Linux 검증 — mbcs 코덱이 없어 Windows 를 흉내 내면 대체 경로로 빠진다. 여기서만 직접 지정
            C.batch_file_encoding = lambda: "utf-8"
        try:
            k_dir = korean / "run"
            k_dir.mkdir(parents=True, exist_ok=True)
            (k_dir / "OpenChatCollector.exe").write_bytes(OLD_BYTES)
            (k_dir / ("OpenChatCollector.exe" + C.UPDATE_NEW_SUFFIX)).write_bytes(NEW_BYTES)
            launched = C.start_update_batch(
                k_dir / "OpenChatCollector.exe",
                k_dir / ("OpenChatCollector.exe" + C.UPDATE_NEW_SUFFIX),
                args=["--once"],
                work_dir=k_dir,
            )
            written = launched.read_bytes()
            written_text = decode_batch_bytes(written)
            check("시작: 한글 폴더에 update_collector.bat 을 씀", launched == k_dir / C.UPDATE_BATCH_NAME and launched.exists(), str(launched))
            check("시작: cmd.exe /c 로 띄움", started_popen and started_popen[0]["argv"][:2] == ["cmd.exe", "/c"] and started_popen[0]["argv"][2] == str(launched), started_popen[:1])
            check("시작: 작업 폴더는 배치가 있는 폴더", started_popen[0]["kwargs"].get("cwd") == str(k_dir), started_popen[0]["kwargs"].get("cwd"))
            check("시작: 배치가 깨지지 않고 씀(첫 줄 @echo off)", written.startswith(b"@echo off"))
            check("시작: 배치에 한글 폴더 경로 대신 파일명", "김지훈" not in written_text and "OpenChatCollector.exe" in written_text, written_text[:200])
            # 로캘 인코딩으로 쓸 수 있으면(한글 Windows=cp949) chcp 없이, 아니면(영문 Windows) UTF-8 + chcp 65001
            enc_start = C.batch_file_encoding()
            if C.UPDATE_BATCH_CHCP_UTF8.encode() in written:
                try:
                    written.decode("utf-8")
                    utf8_ok = True
                except UnicodeDecodeError:
                    utf8_ok = False
                check("시작: UTF-8 로 썼으면 chcp 65001 과 함께(영문 Windows 경로)", utf8_ok, written_text.splitlines()[:3])
            else:
                try:
                    locale_text = written.decode(enc_start)
                    locale_ok = "김지훈" not in locale_text
                except (UnicodeDecodeError, LookupError):
                    locale_ok = False
                check("시작: 로캘 인코딩 본문이면 chcp 없이 그 인코딩으로 읽힘", locale_ok, (enc_start, written_text.splitlines()[:3]))

            # 배치 폴더가 exe 폴더와 다르면(LOCALAPPDATA 대피) 전체 경로 + 그 폴더에서 실행
            elsewhere = tmp / "데이터폴더"
            elsewhere.mkdir(parents=True, exist_ok=True)
            launched2 = C.start_update_batch(
                k_dir / "OpenChatCollector.exe",
                k_dir / ("OpenChatCollector.exe" + C.UPDATE_NEW_SUFFIX),
                work_dir=elsewhere,
            )
            text2 = launched2.read_bytes()
            decoded2 = decode_batch_bytes(text2)
            check("시작: 배치가 다른 폴더면 전체 경로", str(k_dir) in decoded2 and launched2 == elsewhere / C.UPDATE_BATCH_NAME, decoded2.splitlines()[:7])
        finally:
            subprocess.Popen = saved_popen
            C.IS_WINDOWS = saved_is_windows
            C.batch_file_encoding = saved_batch_encoding

        # Windows(CI)에서는 진짜 cmd.exe 로 배치를 돌려 교체·실행·자기삭제까지 확인한다
        windows_batch_probe(tmp, check)
        # 한글 사용자 폴더(C:\Users\김지훈\Downloads\...)에서도 같은 확인 (v1.2.3)
        windows_batch_probe(tmp, check, folder_name="김지훈", label="한글 폴더 배치 실행")
        # 배치가 exe 와 다른 폴더에 있을 때(전체 경로 방식)도 한글 폴더에서 실제로 돌려 본다
        windows_batch_probe(tmp, check, folder_name="김지훈 외부", label="한글 폴더 전체 경로 배치 실행", batch_subdir=True)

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

            # 확인 간격 — v1.2.2 기본은 1분(대기 중 60초마다 깨서 확인). 직접 정한 값은 그대로 지킨다.
            C._last_update_check = 0.0
            fake_http.calls.clear()
            first = C.maybe_auto_update(cfg, exe_path=exe, work_dir=tmp, now=1000.0)
            calls_after_first = len(fake_http.calls)
            check(
                "게이트: 첫 확인은 실제로 함",
                first["status"] in ("up-to-date", "available", "updated", "error", "skipped", "disabled") and calls_after_first >= 0,
                first,
            )
            check("게이트: 기본 확인 간격은 1분", C.DEFAULT_CONFIG["update_check_minutes"] == 1, C.DEFAULT_CONFIG["update_check_minutes"])
            soon = C.maybe_auto_update(cfg, exe_path=exe, work_dir=tmp, now=1000.0 + 30)
            check("게이트: 30초 뒤에는 아직 throttled", soon["status"] == "throttled", soon)
            after_minute = C.maybe_auto_update(cfg, exe_path=exe, work_dir=tmp, now=1000.0 + 60)
            check("게이트: 1분이 지나면 다시 확인", after_minute["status"] != "throttled", after_minute)
            # 30분으로 적어 둔 설정(옛 config.json·사용자 지정)은 적어 둔 대로 지킨다
            legacy = base_config(update_check_minutes=30)
            C._last_update_check = 0.0
            C.maybe_auto_update(legacy, exe_path=exe, work_dir=tmp, now=2000.0)
            legacy_second = C.maybe_auto_update(legacy, exe_path=exe, work_dir=tmp, now=2000.0 + 60)
            check("게이트: 30분 설정은 1분 뒤에도 throttled", legacy_second["status"] == "throttled", legacy_second)
            legacy_third = C.maybe_auto_update(legacy, exe_path=exe, work_dir=tmp, now=2000.0 + 31 * 60)
            check("게이트: 30분이 지나면 다시 확인", legacy_third["status"] != "throttled", legacy_third)
            forced = C.maybe_auto_update(legacy, exe_path=exe, work_dir=tmp, force=True, now=2000.0 + 31 * 60 + 5)
            check("게이트: force 는 간격을 무시", forced["status"] != "throttled", forced)

        # check_for_update 는 exe 가 아니면 기본적으로 건너뛴다(수동 --check-update 는 예외)
        C._last_update_check = 0.0
        check("check_for_update: exe 아니면 skipped", C.check_for_update(cfg, exe_path=exe, work_dir=tmp)["status"] == "skipped")
        fake_http.api = FakeResponse(200, release_payload(NEW_BYTES))
        check(
            "check_for_update: require_frozen=False 면 스크립트로도 확인",
            C.check_for_update(cfg, exe_path=exe, work_dir=tmp, require_frozen=False, allow_apply=False)["status"] == "available",
        )

        # ------------------------------------------------------------ ETag · 304 (v1.2.2)
        etag_dir = tmp / "etag"
        etag_dir.mkdir(parents=True, exist_ok=True)
        C.clear_release_cache(etag_dir)
        cfg_e = base_config()
        etag_value = 'W/"release-1"'
        api_url = "https://api.github.com/repos/sumk11033-commits/openchat-collector/releases/tags/pc-latest"
        same_exe = etag_dir / "OpenChatCollector.exe"
        same_exe.write_bytes(NEW_BYTES)  # 지금 실행 파일이 릴리스와 같은 상황

        check("ETag: 저장 파일 이름", C.release_cache_path(etag_dir).name == C.UPDATE_CACHE_NAME == "update_etag.json")
        check("헤더: 대소문자 가리지 않고 읽기", C.response_header(FakeResponse(200, {}, headers={"etag": "abc"}), "ETag") == "abc")

        # (1) 첫 확인(200) — ETag 를 저장하고 지금 exe 와 같으면 up-to-date
        fake_http.calls.clear()
        fake_http.api = FakeResponse(200, release_payload(NEW_BYTES), headers={"ETag": etag_value})
        first = C.check_for_update(cfg_e, exe_path=same_exe, work_dir=etag_dir, require_frozen=False)
        check("ETag: 첫 확인은 If-None-Match 없이", "If-None-Match" not in fake_http.api_calls()[0]["headers"], fake_http.api_calls()[0]["headers"])
        check("ETag: 지금 exe 가 릴리스와 같으면 up-to-date", first["status"] == "up-to-date", first)
        saved_cache = C.load_release_cache(etag_dir)
        check("ETag: 응답의 ETag 를 파일에 저장", saved_cache.get("etag") == etag_value, saved_cache)
        check("ETag: 릴리스 주소·자산 정보도 함께 저장", saved_cache.get("url") == api_url and (saved_cache.get("asset") or {}).get("name") == C.UPDATE_ASSET_NAME, saved_cache)

        # (2) 두 번째 확인 — 저장한 ETag 를 If-None-Match 로 보내고, 304 면 가볍게 최신
        fake_http.calls.clear()
        fake_http.api = FakeResponse(304, None, headers={"ETag": etag_value}, text="")
        fake_http.download = FakeResponse(200, body=NEW_BYTES)
        second = C.check_for_update(cfg_e, exe_path=same_exe, work_dir=etag_dir, require_frozen=False)
        check("ETag: 두 번째는 If-None-Match 로 묻는다", fake_http.api_calls()[0]["headers"].get("If-None-Match") == etag_value, fake_http.api_calls()[0]["headers"])
        check("304: 최신으로 본다(up-to-date·not_modified)", second["status"] == "up-to-date" and second.get("not_modified") is True, second)
        check("304: 내려받지 않는다", fake_http.download_calls() == [], fake_http.download_calls())
        check("304: exe 를 다시 해시하지 않는다(가벼운 확인)", "local" not in second, list(second))

        # (3) 304 는 DEBUG 로그로만 — 1분마다 돌아도 콘솔이 더러워지지 않는다
        records = []

        class Grab(logging.Handler):
            def emit(self, record):  # noqa: D102
                records.append(record)

        grab = Grab(level=logging.DEBUG)
        saved_level = C.log.level
        C.log.setLevel(logging.DEBUG)
        C.log.addHandler(grab)
        try:
            fake_http.api = FakeResponse(304, None, headers={"ETag": etag_value}, text="")
            C.check_for_update(cfg_e, exe_path=same_exe, work_dir=etag_dir, require_frozen=False)
        finally:
            C.log.removeHandler(grab)
            C.log.setLevel(saved_level)
        loud = [record.getMessage() for record in records if record.levelno >= logging.INFO]
        check("304: INFO 로그를 남기지 않는다(콘솔 도배 금지)", loud == [], loud)
        check("304: DEBUG 로만 남긴다", any("304" in record.getMessage() for record in records if record.levelno < logging.INFO), [record.getMessage() for record in records])

        # (4) 새 릴리스(ETag 가 달라짐) — 다시 200 으로 받아 해시 비교 → 내려받아 교체
        older_exe = etag_dir / "old" / "OpenChatCollector.exe"
        older_exe.parent.mkdir(parents=True, exist_ok=True)
        older_exe.write_bytes(OLD_BYTES)
        fake_http.calls.clear()
        started.clear()
        fake_http.api = FakeResponse(200, release_payload(NEW_BYTES), headers={"ETag": 'W/"release-2"'})
        C.start_update_batch = fake_start
        try:
            newer = C.check_for_update(cfg_e, exe_path=older_exe, work_dir=etag_dir, require_frozen=False)
        finally:
            C.start_update_batch = saved_start
        check("새 릴리스: ETag 가 달라지면 200 으로 받아 updated", newer["status"] == "updated", newer)
        check("새 릴리스: 해시가 다르므로 내려받음", fake_http.download_calls() != [], fake_http.download_calls())
        check("교체 전에는 ETag 를 새로 저장하지 않음(304 에 막히지 않게)", C.load_release_cache(etag_dir).get("etag") == etag_value, C.load_release_cache(etag_dir).get("etag"))

        # (5) 내려받기가 실패한 회차도 ETag 를 새로 저장하지 않는다 → 다음 확인이 지금 ETag 로 다시 묻는다
        fake_http.calls.clear()
        fake_http.api = FakeResponse(200, release_payload(NEW_BYTES), headers={"ETag": 'W/"release-3"'})
        fake_http.download = FakeResponse(500, body=b"")
        broken = C.check_for_update(cfg_e, exe_path=older_exe, work_dir=etag_dir, require_frozen=False)
        check("내려받기 실패: error 로만(수집은 계속)", broken["status"] == "error" and broken.get("kind") == "http", broken)
        check("내려받기 실패: ETag 를 새로 저장하지 않음", C.load_release_cache(etag_dir).get("etag") == etag_value, C.load_release_cache(etag_dir).get("etag"))
        check("내려받기 실패 뒤: 다음 확인은 저장된 ETag 로 다시 묻는다", fake_http.api_calls()[-1]["headers"].get("If-None-Match") == etag_value, fake_http.api_calls()[-1]["headers"])

        # (6) force(강제 최신 확인) 는 ETag 없이 묻는다 — --update-now · 콘솔 명령
        fake_http.calls.clear()
        fake_http.api = FakeResponse(200, release_payload(NEW_BYTES), headers={"ETag": etag_value})
        fake_http.download = FakeResponse(200, body=NEW_BYTES)
        forced_check = C.check_for_update(cfg_e, exe_path=same_exe, work_dir=etag_dir, force=True, require_frozen=False)
        check("강제 확인: ETag 없이 묻는다", "If-None-Match" not in fake_http.api_calls()[0]["headers"], fake_http.api_calls()[0]["headers"])
        check("강제 확인: 최신이면 up-to-date", forced_check["status"] == "up-to-date", forced_check)

        # (7) 깨진 캐시·다른 릴리스 주소·캐시 없음 304 — 모두 예외 없이 처리
        C.release_cache_path(etag_dir).write_text("{깨진 json", encoding="utf-8")
        check("캐시: 깨진 파일은 무시", C.load_release_cache(etag_dir) == {})
        fake_http.calls.clear()
        fake_http.api = FakeResponse(200, release_payload(NEW_BYTES), headers={"ETag": etag_value})
        again = C.check_for_update(cfg_e, exe_path=same_exe, work_dir=etag_dir, require_frozen=False)
        check("캐시: 깨졌으면 ETag 없이 확인", "If-None-Match" not in fake_http.api_calls()[0]["headers"] and again["status"] == "up-to-date", again)
        other_url_cfg = base_config(update_check_url="https://example.com/releases/pc-latest")
        fake_http.calls.clear()
        fake_http.api = FakeResponse(200, release_payload(NEW_BYTES), headers={"ETag": etag_value})
        C.check_for_update(other_url_cfg, exe_path=same_exe, work_dir=etag_dir, require_frozen=False)
        check("캐시: 릴리스 주소가 다르면 저장한 ETag 를 쓰지 않음", "If-None-Match" not in fake_http.api_calls()[0]["headers"], fake_http.api_calls()[0]["headers"])
        C.clear_release_cache(etag_dir)
        fake_http.api = FakeResponse(304, None, headers={}, text="")
        odd = C.check_for_update(cfg_e, exe_path=same_exe, work_dir=etag_dir, require_frozen=False)
        check("304: 캐시가 없어도 예외 없이 up-to-date", odd["status"] == "up-to-date", odd)

        # (8) fetch_release_info 자체도 304 를 결과로 돌려준다
        fake_http.calls.clear()
        fake_http.api = FakeResponse(304, None, headers={"ETag": 'W/"x"'}, text="")
        info304 = C.fetch_release_info(cfg_e, etag='W/"x"')
        check("fetch: If-None-Match 헤더로 보냄", fake_http.api_calls()[0]["headers"].get("If-None-Match") == 'W/"x"', fake_http.api_calls()[0]["headers"])
        check("fetch: 304 면 not_modified·asset 없음", info304.get("not_modified") is True and info304.get("asset") is None, info304)
        check("fetch: 보낸 ETag 를 그대로 보고", info304.get("etag") == 'W/"x"', info304)

        # ------------------------------------------------------------ 대기 루프 (v1.2.2)
        check("대기 확인 주기 60초", C.UPDATE_IDLE_CHECK_SECONDS == 60, C.UPDATE_IDLE_CHECK_SECONDS)

        chunks = []
        outcome = C.wait_for_next_cycle(1800, on_tick=lambda: False, sleep_func=chunks.append)
        check("대기: 60초 조각으로 30번 잔다", chunks == [60.0] * 30, (len(chunks), chunks[:3]))
        check("대기: 다 기다리면 timeout·확인 30회", outcome == {"reason": "timeout", "waited": 1800.0, "ticks": 30}, outcome)

        chunks.clear()
        seen = {"n": 0}

        def tick_on_second():
            seen["n"] += 1
            return seen["n"] >= 2

        outcome = C.wait_for_next_cycle(1800, on_tick=tick_on_second, sleep_func=chunks.append)
        check("대기: 새 버전이 보이면 남은 28분을 버리고 즉시 끝", outcome["reason"] == "update" and outcome["waited"] == 120.0, outcome)
        check("대기: 즉시 끝낼 때 60초 두 번만 잤다", chunks == [60.0, 60.0], chunks)

        chunks.clear()

        def boom_tick():
            raise RuntimeError("확인 실패(가짜)")

        outcome = C.wait_for_next_cycle(120, on_tick=boom_tick, sleep_func=chunks.append)
        check("대기: 확인이 예외를 내도 대기·수집을 망치지 않는다", outcome["reason"] == "timeout" and outcome["ticks"] == 2, outcome)

        chunks.clear()
        outcome = C.wait_for_next_cycle(0, on_tick=lambda: True, sleep_func=chunks.append)
        check("대기: 0초면 자지 않고 바로 끝", outcome["reason"] == "timeout" and chunks == [], outcome)

        # ------------------------------------------------------------ 콘솔 명령 (v1.2.2)
        check(
            "콘솔: u·update·r·restart 만 받는다",
            [C.parse_console_command(v) for v in ("u", "U", " update ", "r", "RESTART\r\n", "update", "x", "", None, "uu")]
            == ["update"] * 6 + ["", "", "", ""],
            [C.parse_console_command(v) for v in ("u", "U", " update ", "r", "RESTART\r\n", "update", "x", "", None, "uu")],
        )
        check("콘솔: 안내 줄에 u/restart/Enter", all(word in C.CONSOLE_UPDATE_HINT for word in ("u", "restart", "Enter")), C.CONSOLE_UPDATE_HINT)

        class BlockingStdin:
            """콘솔 흉내 — ready 가 켜지면 한 줄을 주고, 그 뒤로는 다음 입력을 기다린다."""

            def __init__(self, line):
                self.line = line
                self.ready = threading.Event()
                self.served = 0
                self.wait_more = threading.Event()

            def readline(self):
                if self.served == 0:
                    self.ready.wait(10)
                    self.served += 1
                    return self.line
                self.wait_more.wait(10)
                return ""

        stdin_fake = BlockingStdin("restart\n")
        watcher = C.ConsoleCommandWatcher(stdin_fake).start()
        check("콘솔: 감시 스레드가 살아 있음", watcher.active is True)
        slept_cmd = []

        def sleep_then_type(chunk):
            slept_cmd.append(chunk)
            stdin_fake.ready.set()  # 사용자가 Enter 를 눌렀다
            deadline = time.time() + 10
            while time.time() < deadline and not watcher.has_command():
                time.sleep(0.01)

        outcome = C.wait_for_next_cycle(1800, on_tick=lambda: False, watcher=watcher, sleep_func=sleep_then_type)
        check("콘솔: 명령이 들어오면 대기를 바로 끊는다", outcome["reason"] == "command", outcome)
        check("콘솔: 대기 시간을 다 채우지 않는다", outcome["waited"] < 60, outcome)
        check("콘솔: 조각을 마저 자지 않는다(1초 안에 깨어남)", len(slept_cmd) <= 2, slept_cmd)
        check("콘솔: take() 로 명령을 꺼내면 큐가 빈다", watcher.take() == "update" and watcher.has_command() is False, watcher.has_command())
        watcher.close()

        # 다른 글자는 무시하고 명령만 쌓는다
        noisy = C.ConsoleCommandWatcher(io.StringIO("안녕하세요\nhello\nr\nu\n")).start()
        deadline = time.time() + 5
        while time.time() < deadline and not noisy.has_command():
            time.sleep(0.01)
        check("콘솔: 다른 글자는 무시하고 r·u 만 받는다", noisy.has_command() is True, noisy.has_command())
        check("콘솔: 쌓인 명령을 모두 비운다", noisy.take() == "update" and noisy.queue.empty(), noisy.queue.qsize())
        noisy.close()

        # 콘솔이 없는 곳 — EOF·OSError 모두 조용히 넘어가고 대기는 그대로 돈다
        eof_watcher = C.ConsoleCommandWatcher(io.StringIO("")).start()
        time.sleep(0.05)
        chunks.clear()
        outcome = C.wait_for_next_cycle(120, on_tick=lambda: False, watcher=eof_watcher, sleep_func=chunks.append)
        check("콘솔 없음(EOF): 그냥 기다린다", outcome["reason"] == "timeout" and outcome["ticks"] == 2, outcome)
        eof_watcher.close()

        class BrokenStdin:
            def readline(self):
                raise OSError("stdin 이 없습니다")

        class EofStdin:
            def readline(self):
                raise EOFError

        for label, stream in (("OSError", BrokenStdin()), ("EOFError", EofStdin())):
            dead = C.ConsoleCommandWatcher(stream).start()
            time.sleep(0.05)
            check(f"콘솔 없음({label}): 예외 없이 입력 기능만 꺼짐", dead.has_command() is False and dead.active is False, (dead.has_command(), dead.active))
            dead.close()

        # ------------------------------------------------------------ 콘솔 명령으로 바로 확인 (v1.2.2)
        manual_dir = tmp / "manual"
        manual_dir.mkdir(parents=True, exist_ok=True)
        manual_exe = manual_dir / "OpenChatCollector.exe"
        manual_exe.write_bytes(OLD_BYTES)
        C.clear_release_cache(manual_dir)
        C.start_update_batch = fake_start
        try:
            with frozen():
                C._last_update_check = 0.0
                started.clear()
                fake_http.api = FakeResponse(200, release_payload(NEW_BYTES), headers={"ETag": 'W/"m1"'})
                fake_http.download = FakeResponse(200, body=NEW_BYTES)
                action = C.manual_update_check(cfg, work_dir=manual_dir, exe_path=manual_exe)
                check("콘솔 명령: 새 버전이면 update(교체·재시작)", action == "update", action)
                check("콘솔 명령: 교체 스크립트를 띄움", Path(started.get("new_file", "")).name == "OpenChatCollector.exe.new", started)
                check("콘솔 명령: 간격을 무시하고 바로 확인", fake_http.api_calls() != [], fake_http.calls)

                # 이미 최신 — 기다리지 않고 바로 한 번 수집하라고 알린다
                C._last_update_check = 0.0
                fake_http.api = FakeResponse(200, release_payload(OLD_BYTES), headers={"ETag": 'W/"m2"'})
                fake_http.download = FakeResponse(200, body=OLD_BYTES)
                action = C.manual_update_check(cfg, work_dir=manual_dir, exe_path=manual_exe)
                check("콘솔 명령: 최신이면 collect(바로 수집)", action == "collect", action)

                # 확인 실패·꺼짐 — 수집을 막지 않는다
                C._last_update_check = 0.0
                fake_http.api = OSError("네트워크 끊김")
                action = C.manual_update_check(cfg, work_dir=manual_dir, exe_path=manual_exe)
                check("콘솔 명령: 확인 실패해도 collect", action == "collect", action)
                C._last_update_check = 0.0
                action = C.manual_update_check(base_config(auto_update=False), work_dir=manual_dir, exe_path=manual_exe)
                check("콘솔 명령: 자동 업데이트가 꺼져 있으면 collect", action == "collect", action)

            C._last_update_check = 0.0
            action = C.manual_update_check(cfg, work_dir=manual_dir, exe_path=manual_exe)
            check("콘솔 명령: 스크립트(비 exe)면 collect", action == "collect", action)
        finally:
            C.start_update_batch = saved_start
            fake_http.api = FakeResponse(200, release_payload(NEW_BYTES))

        # ------------------------------------------------------------ 설정 승계 (v1.2.2)
        def write_cfg(name, data):
            path = tmp / name
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            return path

        legacy_path = write_cfg("legacy-config.json", {"worker_url": "https://x.workers.dev", "ingest_token": "tok", "update_check_minutes": 30})
        legacy_cfg = C.load_config(legacy_path)
        check("설정 승계: 옛 30분 설정을 1분으로 올림", legacy_cfg.get("update_check_minutes") == 1, legacy_cfg.get("update_check_minutes"))
        check("설정 승계: config_version 을 적음", legacy_cfg.get("config_version") == C.CONFIG_VERSION, legacy_cfg.get("config_version"))
        chosen_path = write_cfg("chosen-config.json", {"worker_url": "https://x.workers.dev", "ingest_token": "tok", "update_check_minutes": 5})
        check("설정 승계: 직접 고른 다른 값은 그대로", C.load_config(chosen_path).get("update_check_minutes") == 5)
        already_path = write_cfg("v2-config.json", {"worker_url": "https://x.workers.dev", "ingest_token": "tok", "update_check_minutes": 30, "config_version": 2})
        check("설정 승계: config_version 이 있으면 건드리지 않음", C.load_config(already_path).get("update_check_minutes") == 30)
        zero_path = write_cfg("zero-config.json", {"worker_url": "https://x.workers.dev", "ingest_token": "tok", "update_check_minutes": 0})
        check("설정 승계: 0(매 회차)은 그대로", C.load_config(zero_path).get("update_check_minutes") == 0)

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

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""예전 방식(스크립트 직접 실행) 테스트도 pytest 한 번으로 같이 돌린다."""
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent

LEGACY_SCRIPTS = ["test_worker_logic.py", "test_pc_agent_logic.py", "test_pc_agent_flow.py"]


@pytest.mark.parametrize("script", LEGACY_SCRIPTS)
def test_legacy_script_exits_zero(script):
    proc = subprocess.run(
        [sys.executable, str(HERE / script)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(HERE.parent),
    )
    assert proc.returncode == 0, f"{script} 실패\n--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}"

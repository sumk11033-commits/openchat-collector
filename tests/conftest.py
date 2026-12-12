"""pytest 설정.

`test_pc_agent_logic.py` / `test_pc_agent_flow.py` 는 원래
`python tests/test_pc_agent_logic.py` 처럼 직접 실행하도록 만든 스크립트라
모듈 수준에서 sys.exit() 를 부릅니다. pytest 가 그대로 수집하면 수집 단계에서 멈추므로
여기서는 수집하지 않고, `test_legacy_scripts.py` 가 하위 프로세스로 실행해 검증합니다.

    python -m pytest tests -q      # 전체(스크립트 2개 포함) 통과 확인
"""

collect_ignore = ["test_pc_agent_logic.py", "test_pc_agent_flow.py"]

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
import pytest
from modules.runtime.cli_adapter import validate_spec, dry_run, replay, find_ctxt_bin

def get_integration_ctxt_bin() -> str | None:
    """Find ctxt binary for integration tests or return None if not built/available."""
    if "COMPTEXT_CLI_BIN" in os.environ:
        cand = Path(os.environ["COMPTEXT_CLI_BIN"])
        if cand.exists():
            return str(cand)

    # Try looking relative to worktree setup
    repo_root = Path(__file__).resolve().parent.parent.parent
    base_dir = repo_root.parent.parent
    worktree_cli = base_dir / "worktrees" / "comptext-cli"

    candidates = [
        worktree_cli / "target" / "debug" / "ctxt.exe",
        worktree_cli / "target" / "debug" / "ctxt",
        worktree_cli / "target" / "release" / "ctxt.exe",
        worktree_cli / "target" / "release" / "ctxt",
    ]
    for cand in candidates:
        if cand.exists() and cand.is_file():
            return str(cand)

    path_bin = shutil.which("ctxt")
    if path_bin:
        return path_bin

    return None

def test_python_cli_adapter_golden_path_integration(tmp_path: Path) -> None:
    bin_path = get_integration_ctxt_bin()
    if not bin_path:
        pytest.skip("ctxt binary not built or available for integration test.")

    # 1. Prepare paths
    spec_file = tmp_path / "spec.json"
    evidence_file = tmp_path / "evidence.jsonl"
    replay_file = tmp_path / "replay.json"

    # 2. Write valid AgentSpec
    spec_data = {
        "contract_name": "agent-spec",
        "schema_version": "v1",
        "agent_spec_id": "python-adapter-test",
        "intent": "validate",
        "goal": "Verify Python subprocess CLI adapter integration",
        "pipeline": ["echo-step"],
        "outputs": [{"kind": "json", "path": "evidence/run.json"}]
    }
    spec_file.write_text(json.dumps(spec_data))

    # 3. Test validate_spec
    res_val = validate_spec(str(spec_file), bin_path=bin_path)
    assert res_val.get("ok") is True
    assert res_val.get("contract_name") == "agent-spec"
    assert res_val.get("validated") is True

    # 4. Test dry_run
    res_run = dry_run(str(spec_file), str(evidence_file), str(replay_file), bin_path=bin_path)
    assert res_run.get("ok") is True
    assert res_run.get("status") == "success"
    assert "deterministic_root_hash" in res_run
    assert "execution_chain_hash" in res_run

    assert evidence_file.exists()
    assert replay_file.exists()
    assert Path(str(evidence_file) + ".completion.json").exists()

    # 5. Test replay success
    res_replay = replay(str(replay_file), str(evidence_file), bin_path=bin_path)
    assert res_replay.get("ok") is True
    assert res_replay.get("verified") is True

    # 6. Test replay failure on mutated evidence
    lines = evidence_file.read_text().splitlines()
    mutated_lines = [line.replace("fixture.echo", "malicious.tool") for line in lines]
    evidence_file.write_text("\n".join(mutated_lines) + "\n")

    res_replay_fail = replay(str(replay_file), str(evidence_file), bin_path=bin_path)
    assert res_replay_fail.get("contract_name") == "error-envelope"
    assert res_replay_fail.get("error_code") == "REPLAY_VERIFICATION_FAILED"

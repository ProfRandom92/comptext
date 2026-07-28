from __future__ import annotations

import json
import os
import subprocess
from unittest.mock import patch, MagicMock

from modules.runtime.cli_adapter import (
    find_ctxt_bin,
    find_config_path,
    get_allowlisted_env,
    parse_error_envelope,
    run_ctxt_cmd,
    validate_spec,
    dry_run,
    replay,
)

def test_get_allowlisted_env(monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin")
    monkeypatch.setenv("SECRET_TOKEN", "supersecret")
    monkeypatch.setenv("COMPTEXT_CLI_BIN", "/custom/bin/ctxt")

    env = get_allowlisted_env()
    assert "PATH" in env
    assert "COMPTEXT_CLI_BIN" in env
    assert "SECRET_TOKEN" not in env

def test_find_ctxt_bin_custom_override(monkeypatch):
    monkeypatch.setenv("COMPTEXT_CLI_BIN", "/env/bin/ctxt")
    assert find_ctxt_bin("/override/bin/ctxt") == "/override/bin/ctxt"
    assert find_ctxt_bin(None) == "/env/bin/ctxt"

def test_parse_error_envelope_from_stderr():
    stderr = json.dumps({
        "contract_name": "error-envelope",
        "schema_version": "v1",
        "error_code": "CUSTOM_ERR",
        "message": "Error from stderr",
        "details": None
    })
    res = parse_error_envelope("", stderr, 1)
    assert res["error_code"] == "CUSTOM_ERR"
    assert res["message"] == "Error from stderr"

def test_parse_error_envelope_from_stdout():
    stdout = json.dumps({
        "contract_name": "error-envelope",
        "schema_version": "v1",
        "error_code": "STDOUT_ERR",
        "message": "Error from stdout",
        "details": None
    })
    res = parse_error_envelope(stdout, "", 1)
    assert res["error_code"] == "STDOUT_ERR"

def test_parse_error_envelope_fallback():
    res = parse_error_envelope("raw stdout", "raw stderr", 1)
    assert res["contract_name"] == "error-envelope"
    assert res["error_code"] == "NON_ZERO_EXIT"
    assert res["details"]["stderr"] == "raw stderr"
    assert res["details"]["stdout"] == "raw stdout"

@patch("subprocess.run")
def test_run_ctxt_cmd_success(mock_run):
    mock_res = MagicMock()
    mock_res.returncode = 0
    mock_res.stdout = json.dumps({"ok": True, "validated": True})
    mock_run.return_value = mock_res

    res = run_ctxt_cmd(["agent", "validate-spec", "spec.json"], bin_path="/bin/ctxt")
    assert res["ok"] is True
    assert res["validated"] is True

    # Verify subprocess.run args
    args, kwargs = mock_run.call_args
    assert kwargs["shell"] is False
    assert args[0][0] == "/bin/ctxt"
    assert "--json" in args[0]
    assert "agent" in args[0]
    assert "validate-spec" in args[0]
    assert "spec.json" in args[0]

@patch("subprocess.run")
def test_run_ctxt_cmd_timeout(mock_run):
    mock_run.side_effect = subprocess.TimeoutExpired(cmd="ctxt", timeout=5.0)

    res = validate_spec("spec.json", bin_path="/bin/ctxt", timeout=5.0)
    assert res["contract_name"] == "error-envelope"
    assert res["error_code"] == "TIMEOUT"

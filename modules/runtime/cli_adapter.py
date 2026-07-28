"""Python adapter to the Rust runtime CLI for executing and validating agent contracts."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

def find_ctxt_bin(custom_bin: str | None = None) -> str:
    """Locate the ctxt binary from custom argument, COMPTEXT_CLI_BIN env var, or system PATH."""
    if custom_bin:
        return custom_bin
    if "COMPTEXT_CLI_BIN" in os.environ:
        return os.environ["COMPTEXT_CLI_BIN"]
    path_bin = shutil.which("ctxt")
    if path_bin:
        return path_bin
    return "ctxt"

def find_config_path(custom_config: str | None = None) -> str | None:
    """Locate the config path from custom argument, COMPTEXT_CONFIG_PATH env var, or workspace fallback."""
    if custom_config:
        return custom_config
    if "COMPTEXT_CONFIG_PATH" in os.environ:
        return os.environ["COMPTEXT_CONFIG_PATH"]

    # Fallback lookup in worktrees structure
    try:
        current_file = Path(__file__).resolve()
        # modules/runtime/cli_adapter.py -> parent x4 is worktree root parent (worktrees)
        worktrees_dir = current_file.parent.parent.parent.parent
        cli_worktree = worktrees_dir / "comptext-cli"
        cand = cli_worktree / "comptext.example.toml"
        if cand.exists():
            return str(cand)
    except Exception:
        pass

    return None

def get_allowlisted_env() -> dict[str, str]:
    """Build a restricted environment mapping containing only allowlisted keys."""
    allowlist = {
        "PATH", "SYSTEMROOT", "TEMP", "TMP", "USERPROFILE",
        "HOME", "LANG", "LC_ALL"
    }
    filtered = {}
    for k, v in os.environ.items():
        if k in allowlist or k.startswith("COMPTEXT_"):
            filtered[k] = v
    return filtered

def parse_error_envelope(stdout: str, stderr: str, returncode: int) -> dict[str, Any]:
    """Parse stdout/stderr robustly to extract or construct a valid ErrorEnvelope dict."""
    # 1. Try parsing stderr
    if stderr and stderr.strip():
        try:
            data = json.loads(stderr.strip())
            if isinstance(data, dict) and "contract_name" in data:
                return data
        except Exception:
            pass

    # 2. Try parsing stdout
    if stdout and stdout.strip():
        try:
            data = json.loads(stdout.strip())
            if isinstance(data, dict) and "contract_name" in data:
                return data
        except Exception:
            pass

    # 3. Fallback bounded ErrorEnvelope
    max_len = 1024
    stderr_bounded = stderr[:max_len] + ("..." if len(stderr) > max_len else "")
    stdout_bounded = stdout[:max_len] + ("..." if len(stdout) > max_len else "")

    return {
        "contract_name": "error-envelope",
        "schema_version": "v1",
        "error_code": "NON_ZERO_EXIT",
        "message": f"Command exited with status {returncode}",
        "details": {"stderr": stderr_bounded, "stdout": stdout_bounded}
    }

def run_ctxt_cmd(
    args: list[str],
    bin_path: str | None = None,
    config_path: str | None = None,
    timeout: float | None = None,
    cwd: str | None = None,
) -> dict[str, Any]:
    """Execute the ctxt CLI with --json and return parsed output or a structured ErrorEnvelope."""
    resolved_bin = find_ctxt_bin(bin_path)
    resolved_config = find_config_path(config_path)

    cmd = [resolved_bin]
    if resolved_config:
        cmd.extend(["--config", resolved_config])
    cmd.append("--json")
    cmd.extend(args)

    if timeout is None:
        try:
            timeout = float(os.environ.get("COMPTEXT_CLI_TIMEOUT", 30))
        except ValueError:
            timeout = 30.0

    env = get_allowlisted_env()
    execution_cwd = cwd or os.getcwd()

    try:
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            shell=False,
            timeout=timeout,
            cwd=execution_cwd,
            env=env
        )
    except subprocess.TimeoutExpired as e:
        return {
            "contract_name": "error-envelope",
            "schema_version": "v1",
            "error_code": "TIMEOUT",
            "message": f"Command timed out after {timeout} seconds: {e}",
            "details": None
        }
    except Exception as e:
        return {
            "contract_name": "error-envelope",
            "schema_version": "v1",
            "error_code": "EXECUTION_FAILED",
            "message": f"Failed to execute ctxt binary: {e}",
            "details": None
        }

    if res.returncode == 0:
        try:
            return json.loads(res.stdout)
        except Exception as e:
            return {
                "contract_name": "error-envelope",
                "schema_version": "v1",
                "error_code": "MALFORMED_OUTPUT",
                "message": f"Stdout could not be parsed as JSON: {e}",
                "details": {"stdout": res.stdout[:1024]}
            }
    else:
        return parse_error_envelope(res.stdout, res.stderr, res.returncode)

def validate_spec(
    spec_path: str,
    bin_path: str | None = None,
    config_path: str | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Validate an AgentSpec file using the Rust CLI."""
    return run_ctxt_cmd(
        ["agent", "validate-spec", spec_path],
        bin_path=bin_path,
        config_path=config_path,
        timeout=timeout,
    )

def dry_run(
    spec_path: str,
    out_evidence: str,
    out_replay: str,
    bin_path: str | None = None,
    config_path: str | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Execute an AgentSpec in dry-run mode using the Rust CLI."""
    return run_ctxt_cmd(
        [
            "agent", "dry-run",
            "--spec", spec_path,
            "--out-evidence", out_evidence,
            "--out-replay", out_replay
        ],
        bin_path=bin_path,
        config_path=config_path,
        timeout=timeout,
    )

def replay(
    replay_path: str,
    evidence_path: str,
    bin_path: str | None = None,
    config_path: str | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Verify logged evidence against a replay manifest using the Rust CLI."""
    return run_ctxt_cmd(
        [
            "agent", "replay",
            "--replay", replay_path,
            "--evidence", evidence_path
        ],
        bin_path=bin_path,
        config_path=config_path,
        timeout=timeout,
    )

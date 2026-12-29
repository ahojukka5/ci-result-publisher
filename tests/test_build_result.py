#!/usr/bin/env python3
"""load_project_json must not crash the publisher on non-object JSON."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build_result.py"


def load_module():
    spec = importlib.util.spec_from_file_location("build_result", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_non_object_metadata_falls_back() -> None:
    module = load_module()
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "meta.json"
        for payload in ("[]", "null", '"ok"', "1", "true"):
            path.write_text(payload, encoding="utf-8")
            assert module.load_project_json(str(path)) == {}


def test_object_metadata_is_kept() -> None:
    module = load_module()
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "meta.json"
        path.write_text('{"details": {"rows": 2}}\n', encoding="utf-8")
        loaded = module.load_project_json(str(path))
        assert loaded == {"details": {"rows": 2}}


def check_publication(metadata: bytes, warning: str, summary: bytes = b"", status: str = "success") -> dict:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        workspace = root / "workspace"
        runner_temp = root / "runner-temp"
        workspace.mkdir()
        runner_temp.mkdir()
        meta = workspace / "meta.json"
        meta.write_bytes(metadata)
        (workspace / "out.txt").write_text("result", encoding="utf-8")
        summary_path = workspace / "summary.md"
        summary_path.write_bytes(summary)
        step_summary = workspace / "step-summary"
        output = workspace / "github-output"
        env = os.environ.copy()
        env.update(
            {
                "INPUT_ARTIFACT_NAME": "evidence",
                "INPUT_STATUS": status,
                "INPUT_PATHS": "out.txt\n",
                "INPUT_METADATA_FILE": str(meta),
                "INPUT_SUMMARY_FILE": str(summary_path),
                "INPUT_REDACT": "",
                "RUNNER_TEMP": str(runner_temp),
                "GITHUB_WORKSPACE": str(workspace),
                "GITHUB_OUTPUT": str(output),
                "GITHUB_REPOSITORY": "ahojukka5/example",
                "GITHUB_SHA": "0123456789abcdef",
                "GITHUB_RUN_ID": "9",
                "GITHUB_RUN_ATTEMPT": "1",
                "GITHUB_JOB": "publish",
                "GITHUB_STEP_SUMMARY": str(step_summary),
            }
        )
        completed = subprocess.run(
            [sys.executable, str(SCRIPT)],
            cwd=workspace,
            env=env,
            check=False,
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0, completed.stderr
        assert "::warning::" in completed.stderr
        assert warning in completed.stderr
        assert "discard-me" not in completed.stderr
        assert "discard-me" not in completed.stdout
        assert "discard-me" not in step_summary.read_text(encoding="utf-8")
        recorded = ""
        for line in output.read_text(encoding="utf-8").splitlines():
            if line.startswith("result-json-path="):
                recorded = line.split("=", 1)[1]
        result_path = Path(recorded)
        assert result_path.is_file()
        resolved = result_path.resolve()
        assert resolved.is_relative_to(workspace.resolve())
        assert runner_temp.resolve() not in resolved.parents
        assert resolved == meta.resolve()
        result = json.loads(resolved.read_text(encoding="utf-8"))
        assert result["schema"] == "private-ci-result-v1"
        assert result["status"] == status
        assert result["source_sha"] == env["GITHUB_SHA"]
        assert result["outputs"] == [{"path": "out.txt", "kind": "unspecified"}]
        return result


def test_main_publishes_default_envelope_for_a_list() -> None:
    check_publication(b"[]\n", "not an object")


def test_undecodable_metadata() -> None:
    result = check_publication(b"\xff", "metadata-file", b"Build complete", status="failure")
    assert result["summary"] == "Build complete"


def test_undecodable_summary() -> None:
    result = check_publication(b'{"extra":42}', "summary-file", b"discard-me\xff")
    assert result["extra"] == 42
    assert result["summary"] == load_module().default_summary("success")


def main() -> None:
    test_non_object_metadata_falls_back()
    test_object_metadata_is_kept()
    test_main_publishes_default_envelope_for_a_list()
    test_undecodable_metadata()
    test_undecodable_summary()
    print("ok")


if __name__ == "__main__":
    main()

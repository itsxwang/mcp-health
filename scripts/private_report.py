#!/usr/bin/env python3
"""One-off private report runner.

Same install -> handshake -> list -> one-call pipeline as the public harness,
but accepts non-secret env *values* from the spec:

    {"slug": "...", "source": "npm", "identifier": "...", "version": "...",
     "env_required": ["FOO"], "env_values": {"FOO": "bar"}, "cli_args": []}

Usage: .venv/bin/python scripts/private_report.py spec.json out.json
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from harness import sandbox  # noqa: E402
from harness.install import install_and_build_argv  # noqa: E402
from harness.probe import run_probe  # noqa: E402
from harness.oneshot import TIMEOUTS, _status_from_phases  # noqa: E402


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: private_report.py spec.json out.json", file=sys.stderr)
        return 2
    spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    out_path = Path(sys.argv[2])
    tmpdir = Path(tempfile.mkdtemp(prefix="mcphi-private-",
                                   dir=os.environ.get("MCPHI_TMPBASE", "/tmp/opencode")))
    net_isolate, net_method, _ = sandbox.detect_network_isolation()
    result = {
        "slug": spec.get("slug"), "name": spec.get("name"),
        "status": "fail", "stage": "init", "error": None,
        "net_isolated": net_isolate, "isolation": {"method": net_method},
        "env_placeholders": [], "env_overrides": sorted((spec.get("env_values") or {}).keys()),
    }
    try:
        inst = install_and_build_argv(spec, tmpdir, timeout=180.0)
        result["install"] = {
            "ok": inst["ok"], "method": inst["method"], "seconds": inst["seconds"],
            "error": inst["error"],
        }
        result["argv"] = inst.get("argv") if inst.get("ok") else None
        if inst.get("ok"):
            env = sandbox.safe_env(tmpdir, inst.get("run_env") or {})
            for name in spec.get("env_required") or []:
                env[name] = "mcp-health-index-placeholder"
            for name, value in (spec.get("env_values") or {}).items():
                env[str(name)] = str(value)
            probe = run_probe(inst["argv"], env, tmpdir, TIMEOUTS, net_isolate, tmpdir)
            result["phases"] = probe["phases"]
            result["errors"] = probe["errors"]
            result["stderr_tail"] = probe["stderr_tail"]
            result["status"], result["stage"] = _status_from_phases(inst, probe["phases"])
        else:
            result["stage"] = "install"
            result["errors"] = [inst.get("error") or "install failed"]
    except BaseException as e:  # noqa: BLE001
        result["error"] = f"{type(e).__name__}: {e}"[:400]
        result["errors"] = (result.get("errors") or []) + [traceback.format_exc()[-500:]]
    finally:
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(result, ensure_ascii=False, default=str, indent=2),
                                encoding="utf-8")
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
    print(json.dumps({k: result.get(k) for k in ("slug", "status", "stage", "error")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

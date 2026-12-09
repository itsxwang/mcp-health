#!/usr/bin/env python3
"""Render a private, config-aware MCP report from private_report.py output.

Usage:
    python3 scripts/render_private_report.py result.json \
        --spec data/specs/<slug>.json \
        --out /tmp/report.html \
        --client "Buyer Name <buyer@example.com>"

The report is a single self-contained HTML file (no external assets) that can
be emailed as an attachment and printed to PDF from the browser. It includes
only non-secret information: env var *names*, never values.
"""
from __future__ import annotations

import argparse
import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path


def esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def load(path: str | None) -> dict:
    if not path:
        return {}
    return json.loads(Path(path).read_text(encoding="utf-8"))


def fmt_seconds(value) -> str:
    if value is None:
        return "—"
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return esc(value)
    if seconds < 1:
        return f"{seconds * 1000:.0f} ms"
    return f"{seconds:.2f} s"


def env_names(result: dict, spec: dict) -> list[str]:
    names: set[str] = set()
    for key in ("env_required",):
        for name in spec.get(key) or []:
            names.add(str(name))
    for key in ("env_placeholders", "env_overrides"):
        for name in result.get(key) or []:
            names.add(str(name))
    text = " ".join(result.get("errors") or []) + " " + (result.get("stderr_tail") or "")
    for match in re.finditer(
        r"(?i:environment variable|env var|missing|required)[^A-Za-z0-9_]{0,24}([A-Z][A-Z0-9_]{2,})",
        text,
    ):
        names.add(match.group(1))
    for match in re.finditer(r"legacy:\s*([A-Z][A-Z0-9_]{2,})", text):
        names.add(match.group(1))
    stop = {"MCP", "API", "HTTP", "HTTPS", "JSON", "URL", "URI", "README", "STDERR", "STDOUT", "ERROR", "WARNING", "MISSING", "REQUIRED", "NODE", "PYTHON", "ENV", "TRUE", "FALSE", "NULL"}
    return sorted(n for n in names if n not in stop)


def phase_detail(name: str, phase: dict) -> str:
    if not phase:
        return "not reached"
    if name == "handshake":
        info = phase.get("server_info") or {}
        if info:
            bits = [str(info.get("name") or "").strip(), str(info.get("version") or "").strip()]
            label = " ".join(b for b in bits if b)
            if label:
                return f"server: {label}"
    if name == "list_tools":
        count = phase.get("count")
        if count is not None:
            return f"{count} tool{'s' if count != 1 else ''} listed"
    if name == "list_resources":
        count = phase.get("count")
        if count is not None:
            return f"{count} resource{'s' if count != 1 else ''} listed"
    if name == "call":
        if phase.get("attempted") is False:
            return "skipped"
        tool = phase.get("tool")
        if tool:
            return f"tool: {tool}"
    return phase.get("error") or phase.get("note") or "ok"


def stage_table(result: dict) -> str:
    rows = []
    install = result.get("install") or {}
    install_ok = install.get("ok")
    rows.append(
        "<tr><td><code>install</code></td>"
        f"<td>{'✅ pass' if install_ok else '❌ fail'}</td>"
        f"<td>{fmt_seconds(install.get('seconds'))}</td>"
        f"<td>{esc(install.get('error') or install.get('method') or '—')}</td></tr>"
    )
    phases = result.get("phases") or {}
    order = ["handshake", "list_tools", "list_resources", "call"]
    for name in order:
        if name not in phases:
            continue
        phase = phases[name] or {}
        if name == "call" and phase.get("attempted") is False:
            status = "⏭ skipped"
        else:
            status = "✅ pass" if phase.get("ok") else "❌ fail"
        rows.append(
            f"<tr><td><code>{esc(name)}</code></td><td>{status}</td>"
            f"<td>{fmt_seconds(phase.get('seconds'))}</td>"
            f"<td>{esc(phase_detail(name, phase))}</td></tr>"
        )
    return (
        "<table><thead><tr><th>Stage</th><th>Result</th><th>Time</th><th>Detail</th></tr></thead>"
        "<tbody>" + "".join(rows) + "</tbody></table>"
    )


def tool_table(result: dict) -> str:
    tools = (((result.get("phases") or {}).get("list_tools") or {}).get("tools")) or []
    if not tools:
        return "<p class='muted'>No tool list was returned by this run.</p>"
    rows = []
    for tool in tools[:30]:
        required = tool.get("required_args") or []
        req = ", ".join(str(r) for r in required) if required else "—"
        rows.append(
            "<tr><td><code>" + esc(tool.get("name")) + "</code></td>"
            "<td>" + esc(tool.get("description") or "") + "</td>"
            "<td>" + esc(req) + "</td></tr>"
        )
    note = ""
    if len(tools) > 30:
        note = f"<p class='muted'>Showing the first 30 of {len(tools)} tools.</p>"
    return (
        "<table><thead><tr><th>Tool</th><th>Description</th><th>Required args</th></tr></thead>"
        "<tbody>" + "".join(rows) + "</tbody></table>" + note
    )


def ranked_fixes(result: dict, spec: dict, missing_env: list[str]) -> list[tuple[str, str]]:
    stage = str(result.get("stage") or "")
    fixes: list[tuple[str, str]] = []

    if result.get("status") == "pass":
        fixes = [
            (
                "Pin the tested version",
                "Record the exact package version from this report in your README and CI. A passing smoke test "
                "is only reproducible when the version and runtime are pinned.",
            ),
            (
                "Add the same smoke test to CI",
                "Install the package in a clean job, complete a stdio handshake, list tools, and make one "
                "read-only call. Fail the build on any stage error so a release cannot regress silently.",
            ),
            (
                "Re-run after dependency upgrades",
                "Your included re-run is the moment to repeat this exact configuration after a dependency or "
                "runtime upgrade. Compare stage timings, not just pass/fail.",
            ),
        ]
        return fixes

    if stage == "install":
        fixes = [
            (
                "Verify the package name and a runnable version",
                "The install step did not produce a runnable entry point. Check that the npm/PyPI name is exact, "
                "that the pinned version exists, and that the package exposes a <code>bin</code> entry (Node) or a "
                "console script (Python). Install it once by hand with the same command the harness used.",
            ),
            (
                "Match the runtime the package expects",
                "Confirm the Node or Python major version in the package metadata. Native addons may also need a "
                "compiler and headers. Pin the runtime in CI so the same install works on a clean machine.",
            ),
            (
                "Ship a prebuilt or containerized artifact",
                "If the package needs a build step or system libraries, publish a prebuilt tarball or an image. "
                "That removes the most common install failure for buyers who only have a stock Node/Python runtime.",
            ),
        ]
    elif stage == "handshake":
        if missing_env:
            names = ", ".join(f"<code>{esc(n)}</code>" for n in missing_env)
            fixes.append(
                (
                    "Provide the required environment variable(s)",
                    f"The captured stderr names {names}. The public zero-config run cannot supply these, so it "
                    "fails before the handshake. Start the server with the variables set (values redacted here) "
                    "and confirm it stays alive long enough to answer <code>initialize</code>.",
                )
            )
        else:
            fixes.append(
                (
                    "Run the exact launch command by hand",
                    "Run the command shown in “What we ran” in a terminal, with the same environment, and read "
                    "stderr. A process that exits immediately, prints a banner to stdout, or waits for input will "
                    "all look like “Connection closed” to an MCP client.",
                )
            )
        fixes.extend(
            [
                (
                    "Keep stdout clean for JSON-RPC",
                    "stdout is the MCP transport. Move banners, progress bars, and debug prints to stderr. Any "
                    "non-JSON line on stdout can break the handshake even when the server is otherwise healthy.",
                ),
                (
                    "Verify the launch command, args, and working directory",
                    "Use the exact argv from this report. If the package resolves a config file relative to the "
                    "current directory, pass an absolute path or set the working directory explicitly in the MCP "
                    "client config.",
                ),
            ]
        )
    elif stage == "list_tools":
        fixes = [
            (
                "Complete initialization before listing tools",
                "The handshake succeeded, so the process is alive. Make sure the server handles "
                "<code>initialize</code>, waits for <code>notifications/initialized</code>, and only then answers "
                "<code>tools/list</code>. A race here produces an empty or closed response.",
            ),
            (
                "Return a schema-valid tools/list response",
                "Check the response against the MCP schema: every tool needs a <code>name</code> and an "
                "<code>inputSchema</code>. One malformed tool can make the whole list fail to parse.",
            ),
            (
                "Move slow work out of the startup path",
                "If the server loads a large registry or calls a remote API before answering, it may exceed the "
                "client timeout. Lazy-load that work on the first tool call instead.",
            ),
        ]
    elif stage in ("call", "wall_timeout"):
        fixes = [
            (
                "Validate the tool input schema",
                "The harness sends a read-only call with minimal arguments. Make required fields explicit in "
                "<code>inputSchema</code> and return a structured tool error when they are missing instead of "
                "closing the connection.",
            ),
            (
                "Check auth and network for the specific tool",
                "A tool that needs an API key or outbound network access should fail with a readable message. "
                "Confirm the key is present, the endpoint is reachable, and the failure is returned as tool output.",
            ),
            (
                "Bound the call and keep it idempotent",
                "Add an internal timeout and avoid writes or side effects in read-only tools. A call that hangs "
                "past the client deadline looks like a dead server even when the process is healthy.",
            ),
        ]
        if stage == "wall_timeout":
            fixes[0] = (
                "Find the blocking startup step",
                "The whole run hit the wall-clock limit. Add timing logs to stderr around install, config load, "
                "and the first request to see which step blocks. Then move that work off the startup path.",
            )
    else:
        fixes = [
            (
                "Pin the tested version",
                "Record the exact package version from this report in your README and CI. A passing smoke test "
                "is only reproducible when the version and runtime are pinned.",
            ),
            (
                "Add the same smoke test to CI",
                "Install the package in a clean job, complete a stdio handshake, list tools, and make one "
                "read-only call. Fail the build on any stage error so a release cannot regress silently.",
            ),
            (
                "Re-run after dependency upgrades",
                "Your included re-run is the moment to repeat this exact configuration after a dependency or "
                "runtime upgrade. Compare stage timings, not just pass/fail.",
            ),
        ]
    return fixes[:3]


def diagnosis(result: dict, missing_env: list[str]) -> str:
    stage = result.get("stage") or "unknown"
    if result.get("status") == "pass":
        return "The server completed install, handshake, tool listing, and one read-only call with the supplied configuration."
    if stage == "handshake" and missing_env:
        return "The server exits during startup because it requires " + ", ".join(missing_env) + ". The public zero-config run cannot supply those values."
    if stage == "install":
        return "The package could not be installed or did not expose a runnable entry point."
    if stage == "handshake":
        return "The process did not complete an MCP stdio handshake. The stderr tail below is the first place to look."
    if stage == "list_tools":
        return "The handshake succeeded, but the server did not return a usable tool list."
    if stage == "call":
        return "The handshake and tool list succeeded, but the read-only call did not complete."
    if stage == "wall_timeout":
        return "The run hit the wall-clock limit before completing the pipeline."
    return "The run did not complete the full pipeline."


def render(result: dict, spec: dict, client: str, sample: bool = False) -> str:
    slug = result.get("slug") or spec.get("slug") or "server"
    name = spec.get("title") or result.get("name") or slug
    package = spec.get("identifier") or result.get("name") or slug
    version = spec.get("version") or "—"
    source = spec.get("source") or "—"
    repo = spec.get("repo_url") or ""
    status = str(result.get("status") or "fail").upper()
    stage = result.get("stage") or "—"
    missing = env_names(result, spec)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    report_id = "MPR-" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + re.sub(r"[^A-Za-z0-9]+", "-", slug)[:28]
    verdict_class = "pass" if status == "PASS" else ("partial" if status == "PARTIAL" else "fail")
    verdict_label = {"PASS": "PASS", "PARTIAL": "PARTIAL", "FAIL": "FAIL"}.get(status, status)
    verdict_line = (
        "PASS — full pipeline completed"
        if status == "PASS"
        else f"{verdict_label} — stopped at {stage}"
    )

    fixes_html = "".join(
        f"<li><strong>{esc(title)}</strong><p>{body}</p></li>" for title, body in ranked_fixes(result, spec, missing)
    )
    errors = result.get("errors") or []
    errors_html = (
        "<ul class='errors'>" + "".join(f"<li><code>{esc(e)}</code></li>" for e in errors) + "</ul>"
        if errors
        else "<p class='muted'>No structured error was captured.</p>"
    )
    stderr = result.get("stderr_tail") or ""
    stderr_html = (
        "<pre class='stderr'>" + esc(stderr) + "</pre>"
        if stderr.strip()
        else "<p class='muted'>The server wrote nothing to stderr.</p>"
    )
    env_html = (
        ", ".join(f"<code>{esc(n)}</code>" for n in missing)
        if missing
        else "<span class='muted'>none supplied or detected</span>"
    )
    argv = result.get("argv") or []
    argv = [re.sub(r"/tmp/[^ ]*?/mcphi-(?:private|run)-[^/]+/", "<sandbox>/", str(a)) for a in argv]
    argv_html = "<pre class='cmd'>" + esc(" ".join(argv)) + "</pre>" if argv else "<p class='muted'>No launch command was captured.</p>"
    isolation = (result.get("isolation") or {}).get("method") or ("network-isolated" if result.get("net_isolated") else "none")
    install = result.get("install") or {}
    repo_html = f"<p class='muted'>Repository: <a href='{esc(repo)}'>{esc(repo)}</a></p>" if repo else ""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MCP Private Report — {esc(name)}</title>
<style>
  :root {{ color-scheme: light; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: #eef2f7; color: #0f172a; font: 16px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }}
  .page {{ max-width: 860px; margin: 32px auto; background: #fff; border-radius: 16px; overflow: hidden; box-shadow: 0 10px 40px rgba(15,23,42,.12); }}
  header {{ background: #0b1220; color: #e2e8f0; padding: 34px 40px 28px; }}
  .brand {{ font-size: 12px; letter-spacing: .14em; text-transform: uppercase; color: #7ee0c0; font-weight: 700; }}
  h1 {{ margin: 10px 0 8px; font-size: 30px; line-height: 1.15; letter-spacing: -.02em; }}
  .meta {{ color: #9fb0d0; font-size: 13px; }}
  .badge {{ display: inline-block; margin-top: 16px; padding: 6px 14px; border-radius: 999px; font-size: 13px; font-weight: 800; letter-spacing: .08em; }}
  .badge.pass {{ background: rgba(126,224,192,.16); color: #7ee0c0; border: 1px solid rgba(126,224,192,.5); }}
  .badge.partial {{ background: rgba(251,191,36,.14); color: #fbbf24; border: 1px solid rgba(251,191,36,.45); }}
  .badge.fail {{ background: rgba(248,113,113,.14); color: #f87171; border: 1px solid rgba(248,113,113,.45); }}
  main {{ padding: 30px 40px 36px; }}
  h2 {{ font-size: 19px; margin: 30px 0 10px; letter-spacing: -.01em; }}
  h2:first-child {{ margin-top: 0; }}
  p {{ margin: 0 0 12px; }}
  .summary {{ background: #f8fafc; border: 1px solid #e2e8f0; border-left: 4px solid #7ee0c0; border-radius: 10px; padding: 16px 18px; }}
  .summary.fail {{ border-left-color: #f87171; }}
  .summary.partial {{ border-left-color: #fbbf24; }}
  .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px 24px; margin: 12px 0 0; }}
  .grid div {{ font-size: 14px; }}
  .grid .k {{ color: #64748b; display: block; font-size: 11px; text-transform: uppercase; letter-spacing: .08em; }}
  code {{ font: 13px/1.45 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; background: #f1f5f9; border: 1px solid #e2e8f0; border-radius: 5px; padding: 1px 5px; }}
  table {{ width: 100%; border-collapse: collapse; margin: 10px 0 16px; font-size: 14px; }}
  th {{ text-align: left; background: #f8fafc; color: #475569; font-size: 11px; letter-spacing: .07em; text-transform: uppercase; padding: 9px 10px; border-bottom: 1px solid #e2e8f0; }}
  td {{ padding: 9px 10px; border-bottom: 1px solid #eef2f7; vertical-align: top; }}
  td code {{ white-space: nowrap; }}
  pre {{ margin: 8px 0 16px; padding: 14px 16px; background: #0b1220; color: #e2e8f0; border-radius: 10px; overflow-x: auto; font: 12.5px/1.5 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; white-space: pre-wrap; word-break: break-word; }}
  pre.cmd {{ background: #f8fafc; color: #0f172a; border: 1px solid #e2e8f0; }}
  .errors {{ margin: 8px 0 16px; padding-left: 20px; }}
  .errors li {{ margin: 0 0 6px; }}
  .errors code {{ background: #fef2f2; border-color: #fecaca; color: #991b1b; }}
  ol.fixes {{ margin: 10px 0 0; padding-left: 22px; }}
  ol.fixes li {{ margin: 0 0 14px; padding-left: 4px; }}
  ol.fixes li p {{ margin: 4px 0 0; color: #334155; font-size: 14.5px; }}
  .muted {{ color: #64748b; font-size: 14px; }}
  .note {{ background: #f0fdfa; border: 1px solid #99f6e4; border-radius: 10px; padding: 14px 16px; font-size: 14px; }}
  footer {{ padding: 22px 40px 30px; border-top: 1px solid #e2e8f0; color: #64748b; font-size: 12.5px; }}
  .print {{ float: right; margin-top: 4px; border: 1px solid #cbd5e1; background: #fff; color: #0f172a; border-radius: 8px; padding: 7px 12px; font: inherit; font-size: 13px; cursor: pointer; }}
  .sample {{ background: #fffbeb; border-bottom: 1px solid #fde68a; color: #92400e; padding: 10px 40px; font-size: 13px; font-weight: 600; }}
  a {{ color: #0f766e; }}
  @media (max-width: 640px) {{
    .page {{ margin: 0; border-radius: 0; }}
    header, main, footer {{ padding-left: 20px; padding-right: 20px; }}
    .grid {{ grid-template-columns: 1fr; }}
    h1 {{ font-size: 25px; }}
  }}
  @media print {{
    body {{ background: #fff; }}
    .page {{ margin: 0; max-width: none; box-shadow: none; border-radius: 0; }}
    .print {{ display: none; }}
    h2 {{ break-after: avoid; }}
    table, pre, .summary {{ break-inside: avoid; }}
  }}
</style>
</head>
<body>
<div class="page">
<header>
  <div class="brand">MCP Health Index · Private Report</div>
  <h1>{esc(name)}</h1>
  <div class="meta">{esc(package)} {('· v' + esc(version)) if version != '—' else ''} · {esc(now)} · {esc(report_id)}</div>
  <div class="badge {verdict_class}">{esc(verdict_line)}</div>
</header>
{('<div class="sample">SAMPLE REPORT — a real run of a public package, published with the package&rsquo;s public error output. Your report uses your own pinned version and configuration.</div>') if sample else ''}
<main>
  <h2>Summary</h2>
  <div class="summary {verdict_class}">
    <p><strong>{esc(diagnosis(result, missing))}</strong></p>
    <div class="grid">
      <div><span class="k">Package</span>{esc(package)}</div>
      <div><span class="k">Pinned version</span>{esc(version)}</div>
      <div><span class="k">Source</span>{esc(source)}</div>
      <div><span class="k">Install method</span>{esc(install.get('method') or '—')}</div>
      <div><span class="k">Env var names</span>{env_html}</div>
      <div><span class="k">Network isolation</span>{esc(isolation)}</div>
    </div>
    {repo_html}
  </div>

  <h2>Stage results</h2>
  {stage_table(result)}

  <h2>What we ran</h2>
  {argv_html}
  <p class="muted">Environment variable values are never included in this report. Only names are shown, so the report can be forwarded safely.</p>

  <h2>Exact error</h2>
  {errors_html}
  <h2>Server stderr (tail)</h2>
  {stderr_html}

  <h2>Tool inventory</h2>
  {tool_table(result)}

  <h2>Three ranked fixes</h2>
  <p class="muted">Ordered by likely impact for this failure stage. Each fix is specific to the observed run.</p>
  <ol class="fixes">{fixes_html}</ol>

  <h2>Next step</h2>
  <div class="note">
    <strong>One re-run is included.</strong> Ship a change, then reply to the delivery email with the new
    version and any changed non-secret env names. The same pipeline will be run again and you will receive
    an updated report. Never send production secrets or private keys.
  </div>
</main>
<footer>
  <button class="print" onclick="window.print()">Print / Save as PDF</button>
  <div>Prepared {esc(now)} for {esc(client) if client else 'the purchasing team'}.</div>
  <div>MCP Health Index · private config-aware report · support: <a href="mailto:vedansh.desk@gmail.com">vedansh.desk@gmail.com</a></div>
  <div>Results are specific to the pinned version and configuration supplied. This is a smoke test, not a security audit.</div>
</footer>
</div>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Render a private MCP report as self-contained HTML")
    parser.add_argument("result", help="result JSON from scripts/private_report.py")
    parser.add_argument("--spec", help="spec JSON used for the run (for package/version metadata)")
    parser.add_argument("--out", required=True, help="output HTML path")
    parser.add_argument("--client", default="", help="optional client name/email for the footer")
    parser.add_argument("--sample", action="store_true", help="add a visible SAMPLE banner (for the public example)")
    args = parser.parse_args()
    result = load(args.result)
    spec = load(args.spec)
    html_doc = render(result, spec, args.client, sample=args.sample)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html_doc, encoding="utf-8")
    print(f"wrote {out} ({len(html_doc)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

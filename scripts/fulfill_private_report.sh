#!/usr/bin/env bash
# Fulfill one private MCP report: run the config-aware probe, then render the
# self-contained HTML report. Usage:
#   scripts/fulfill_private_report.sh spec.json outdir ["Buyer Name <email>"]
set -euo pipefail
cd "$(dirname "$0")/.."

SPEC="${1:?usage: fulfill_private_report.sh spec.json outdir [client]}"
OUTDIR="${2:?usage: fulfill_private_report.sh spec.json outdir [client]}"
CLIENT="${3:-}"

mkdir -p "$OUTDIR"
SLUG=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("slug") or "server")' "$SPEC")
RESULT="$OUTDIR/$SLUG-result.json"
REPORT="$OUTDIR/$SLUG-report.html"

.venv/bin/python scripts/private_report.py "$SPEC" "$RESULT"
if [ -n "$CLIENT" ]; then
  .venv/bin/python scripts/render_private_report.py "$RESULT" --spec "$SPEC" --out "$REPORT" --client "$CLIENT"
else
  .venv/bin/python scripts/render_private_report.py "$RESULT" --spec "$SPEC" --out "$REPORT"
fi
echo "$REPORT"

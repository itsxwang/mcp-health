#!/usr/bin/env bash
# Daily MCP Health run (local replacement for .github/workflows/daily.yml,
# whose scheduled Actions runs never fired). Mirrors the workflow steps:
#   intake -> rotating batch of 40 -> sitegen -> gh-pages.
# Must run under .venv/bin/python (the system python lacks the mcp SDK).
#
# Runs every 10 minutes from cron with a 20h freshness guard, so a laptop
# suspend/resume can't skip a day (the old 05:15-only schedule did exactly
# that). flock prevents overlapping runs.
set -u
cd "$(dirname "$0")/.."
PY="$PWD/.venv/bin/python"
STAMP="data/.last_daily_complete"
LOCK="/tmp/mcphi-daily.lock"

exec 9>"$LOCK"
flock -n 9 || { echo "daily: another run is active"; exit 0; }

if [ -f "$STAMP" ] && [ -n "$(find "$STAMP" -mmin -1200 2>/dev/null)" ]; then
  exit 0
fi

echo "daily: starting $(date -u +%FT%TZ)"
"$PY" -m harness.intake || true          # pick up submitted GitHub issues
"$PY" -m harness.run --force --limit 40 --workers 4 || true
"$PY" sitegen.py || true

# publish site/ to the orphan gh-pages branch (isolated worktree deploy)
bash scripts/deploy_site.sh
rc=$?
if [ "$rc" -eq 0 ]; then
  touch "$STAMP"
  echo "daily: complete $(date -u +%FT%TZ)"
fi
exit "$rc"

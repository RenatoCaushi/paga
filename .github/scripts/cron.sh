#!/usr/bin/env bash
# Used by the GitHub Actions workflows in .github/workflows/.
#   cron.sh wake          wait (max ~3 min) until the Render service is awake
#   cron.sh call <path>   call a cron endpoint with X-Sync-Token, fail unless "ok": true
set -euo pipefail

site="${SITE_URL:-https://llogaritpagen.onrender.com}"
site="${site%/}"

wake() {
  local deadline=$((SECONDS + 180)) body
  until body=$(curl -fsS --max-time 30 "$site/robots.txt" 2>/dev/null) && grep -q "Sitemap" <<<"$body"; do
    if (( SECONDS >= deadline )); then
      echo "::error::The site did not wake up within 3 minutes."
      exit 1
    fi
    echo "Waiting for the site to wake up..."
    sleep 10
  done
  echo "The site is awake."
}

call() {
  local path="$1" out code body
  if [[ -z "${SYNC_TOKEN:-}" ]]; then
    echo "::error::The SYNC_TOKEN repository secret is not set."
    exit 1
  fi
  out=$(curl -sS --max-time 90 -H "X-Sync-Token: $SYNC_TOKEN" -w $'\n%{http_code}' "$site$path")
  code="${out##*$'\n'}"
  body="${out%$'\n'*}"
  echo "HTTP $code: ${body:0:500}"   # the endpoints only return counts, never secrets
  if [[ "$code" != 200 ]] || ! jq -e '.ok == true' >/dev/null 2>&1 <<<"$body"; then
    echo "::error::$path failed (HTTP $code)."
    exit 1
  fi
}

case "${1:-}" in
  wake) wake ;;
  call) call "${2:?usage: cron.sh call <path>}" ;;
  *) echo "usage: cron.sh wake | call <path>" >&2; exit 2 ;;
esac

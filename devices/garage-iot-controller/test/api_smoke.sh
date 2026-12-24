#!/bin/sh
# Read-only API check against a running controller with a token (firmware 3.0.0 or later).
# Usage: ./api_smoke.sh <ip-or-host> <token>. Fails at the first answer that is not the expected one.
# Pass LIGHT=1 to also switch the light on for 5 s. It never moves the door.
set -e
base="http://${1:?usage: $0 <ip-or-host> <token>}/api/v1"
auth="Authorization: Bearer ${2:?the access token is needed: every endpoint but /health asks for it}"

# expect <status> <what> <curl arguments...>
expect() {
  want=$1; what=$2; shift 2
  got=$(curl -sS -m 20 -o /dev/null -w "%{http_code}" "$@") || true
  echo "$got $what"
  [ "$got" = "$want" ] || { echo "expected $want" >&2; exit 1; }
}

echo "== without the token"
health=$(curl -fsS -m 5 "$base/health"); echo "$health"
echo "$health" | grep -qx '{"status":"ok","id":"garage-[0-9a-f]\{6\}"}' || { echo "unexpected /health" >&2; exit 1; }
expect 405 "POST /health" -X POST "$base/health"
for path in state info log settings networks nope; do expect 401 "GET /$path" "$base/$path"; done
expect 401 "a wrong method" -X POST "$base/state"
expect 401 "a command" -X POST "$base/light/off"
expect 401 "a wrong token" -H "Authorization: Bearer not-the-token" "$base/state"

echo "== with the token"
for path in info state log settings; do echo "/$path"; curl -fsS -m 5 -H "$auth" "$base/$path"; echo; done
expect 404 "an unknown command" -X POST -H "$auth" "$base/door/nope"
expect 405 "GET of a command" -H "$auth" "$base/light/off"
expect 405 "POST /networks" -X POST -H "$auth" "$base/networks"
expect 403 "a cross-origin POST" -X POST -H "$auth" -H "Origin: http://evil.example" "$base/light/off"
expect 200 "a malformed time (ignored)" -H "$auth" -H "Nexus-Time: yesterday" "$base/state"
nets=$(curl -fsS -m 20 -H "$auth" "$base/networks")  # may scan for ~7 s
echo "$nets" | grep -q '"networks":\[' || { echo "no networks key: $nets" >&2; exit 1; }
echo "200 $(echo "$nets" | grep -o '"rssi"' | wc -l) networks, $(echo "$nets" | grep -o '"age_s":[0-9a-z]*')"
if [ -n "$LIGHT" ]; then
  echo "== light on for 5 s"
  curl -fsS -X POST -H "$auth" "$base/light/on?duration=5"; echo
fi
echo "all as expected"

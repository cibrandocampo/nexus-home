#!/bin/sh
# Read-only API check against a running controller. Usage: ./api_smoke.sh <ip-or-host> [token]
# Pass LIGHT=1 to also switch the light on for 5 s. It never moves the door.
set -e
base="http://${1:?usage: $0 <ip-or-host> [token]}/api/v1"
auth="Authorization: Bearer ${2:-}"

echo "== info";  curl -fsS "$base/info";  echo
echo "== state"; curl -fsS "$base/state"; echo
echo "== unknown command (expects 404; 401 if the device has a token and none was given)"
curl -sS -o /dev/null -w "%{http_code}\n" -X POST -H "$auth" "$base/door/nope"
echo "== cross-origin POST (expects 403)"
curl -sS -o /dev/null -w "%{http_code}\n" -X POST -H "Origin: http://evil.example" "$base/light/off"
echo "== networks without a token (expects 401 when the device has a token; 200 in setup mode)"
curl -sS -o /dev/null -w "%{http_code}\n" "$base/networks"
echo "== networks with POST (expects 405)"
curl -sS -o /dev/null -w "%{http_code}\n" -X POST -H "$auth" "$base/networks"
if [ -n "${2:-}" ]; then
  echo "== networks with the token (expects 200 and a networks list; may scan for ~7 s)"
  nets=$(curl -fsS -m 20 -H "$auth" "$base/networks")
  echo "$nets" | grep -q '"networks":\[' || { echo "no networks key: $nets" >&2; exit 1; }
  echo "200 $(echo "$nets" | grep -o '"rssi"' | wc -l) networks, $(echo "$nets" | grep -o '"age_s":[0-9a-z]*')"
fi
if [ -n "$LIGHT" ]; then
  echo "== light on for 5 s"
  curl -fsS -X POST -H "$auth" "$base/light/on?duration=5"; echo
fi

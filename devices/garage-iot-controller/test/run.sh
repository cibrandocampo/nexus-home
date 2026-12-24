#!/bin/sh
# Builds and runs the host tests for the garage logic (needs g++).
set -e
cd "$(dirname "$0")"
out=$(mktemp)
${CXX:-g++} -std=c++17 -Wall -Wextra -DHOST_TEST -Istubs garage_test.cpp ../firmware/garage.cpp ../firmware/clock.cpp ../firmware/watchdog.cpp ../firmware/settings.cpp ../firmware/api.cpp ../firmware/bootid.cpp -o "$out"
"$out"
${CXX:-g++} -std=c++17 -Wall -Wextra -DHOST_TEST -Istubs fwupdate_test.cpp ../firmware/fwupdate.cpp ../firmware/watchdog.cpp -o "$out"
"$out"
${CXX:-g++} -std=c++17 -Wall -Wextra -DHOST_TEST -Istubs push_test.cpp ../firmware/push.cpp ../firmware/garage.cpp ../firmware/clock.cpp ../firmware/watchdog.cpp ../firmware/settings.cpp ../firmware/api.cpp ../firmware/bootid.cpp -o "$out"
"$out"
${CXX:-g++} -std=c++17 -Wall -Wextra -DHOST_TEST -Istubs scan_test.cpp ../firmware/scan.cpp ../firmware/api.cpp ../firmware/bootid.cpp ../firmware/garage.cpp ../firmware/clock.cpp ../firmware/watchdog.cpp ../firmware/settings.cpp -o "$out"
"$out"
${CXX:-g++} -std=c++17 -Wall -Wextra -DHOST_TEST -Istubs clock_test.cpp ../firmware/clock.cpp ../firmware/bootid.cpp ../firmware/garage.cpp ../firmware/watchdog.cpp ../firmware/settings.cpp -o "$out"
"$out"
rm -f "$out"

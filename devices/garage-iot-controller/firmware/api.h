// The API's JSON answers and the settings comparison, kept apart from http.cpp (WiFi, display) so the
// host tests can check them. http.cpp gathers the live values and calls these.
#pragma once
#include <Arduino.h>
#include "garage.h"
#include "scan.h"
#include "settings.h"

namespace api {

// Writes s as JSON string content (without quotes) into out; returns the length.
size_t esc(char* out, size_t n, const char* s);

struct Network {
  const char* ip;    // "0.0.0.0" when offline
  int         rssi;
  const char* ssid;  // the network the board is on; "" when offline
};

struct Push {
  const char* state;  // "off", "ok" or "failing"
  uint32_t    fails;  // consecutive failures, 0 after a success
};

// Dates are "2026-12-23T17:00:00Z", or null while the board does not know them. Every function
// returns the length of its whole text: n or more means that it did not fit.

// The longest answer written at once: the state, /info, the settings or an error, with what http.cpp puts around it.
constexpr size_t ANSWER_MAX = 2048;

// GET /api/v1/state. Neither the network nor the push status counts as a change (rev is the door's,
// the light's and the settings').
size_t stateJson(char* out, size_t n, const garage::State& s, bool display, const Network& wifi, const Push& push);

struct Info {
  const char* id;
  const char* name;
  const char* mode;  // "normal", "setup" or "unconfigured"
  const char* modemFw;
  const char* resetReason;
  const char* mac;
  bool        auth;  // a token is set
};

// GET /api/v1/info.
size_t infoJson(char* out, size_t n, const Info& i);

// GET /api/v1/log, in parts because the whole does not fit in RAM: this, the entries separated by commas,
// newest first, and "]}".
constexpr size_t LOG_PART = 192;  // the longest part
size_t logHeadJson(char* out, size_t n, const garage::State& s);
size_t logEntryJson(char* out, size_t n, uint32_t seq, const garage::LogEntry& e);

// GET /api/v1/networks, in parts too: "{\"networks\":[", each network of the table separated by commas, and this end
// with how old the list is (null: never scanned successfully). now: millis(); date: the same moment, 0 = unknown.
constexpr size_t NETWORK_PART = 256;  // the longest part
size_t networkJson(char* out, size_t n, const scan::Net& net);
size_t networksTailJson(char* out, size_t n, const scan::Table& t, uint32_t now, uint32_t date);

// GET /api/v1/settings, and the "settings" of a POST. The WiFi password is never in it.
size_t settingsJson(char* out, size_t n, const settings::Data& d, bool showToken, bool stored, bool wifiTrying);

// Whether a settings POST changed anything that is saved, field by field (bytes after a string's
// end may differ).
bool settingsDiff(const settings::Data& a, const settings::Data& b);

}  // namespace api

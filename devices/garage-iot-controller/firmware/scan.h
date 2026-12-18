// The WiFi networks the board can see, for the network pickers of the setup page and Settings
// (GET /api/v1/networks). The WiFi module's AT+WIFISCAN reply is read straight from its UART with a
// fixed line buffer: WiFi.scanNetworks() keeps only 10 access points, and its reply buffer grows on the
// heap (see NOTES, "WiFi scan").
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace scan {

constexpr uint8_t  MAX_NETS = 20;
constexpr uint32_t CACHE_MS = 10000;  // a new scan only if the last one is at least this old
constexpr uint32_t GUARD_MS = 12000;  // the module's own scan wait is 10 s: past this it is not answering

struct Net {
  char   ssid[33];
  int8_t rssi;
  bool   secure;
};

struct Table {
  Net      nets[MAX_NETS];  // strongest first
  uint8_t  count;
  uint32_t at;     // millis() of the last successful scan
  bool     valid;  // a scan succeeded at least once
};

// One line of the reply, "SSID | BSSID | RSSI | CHANNEL | SECURITY" (no \r\n). Lines it does not
// understand, hidden networks and SSIDs over 32 bytes are ignored. One entry per SSID (the best RSSI),
// the MAX_NETS strongest kept.
void line(Table& t, const char* line);

// Where the reply comes from: the module's UART on the board, a string in the host tests.
struct Source {
  virtual int      read() = 0;  // next byte, or -1 when none is there yet
  virtual void     write(const char* s) = 0;
  virtual void     flushInput() = 0;
  virtual uint32_t ms() = 0;
};

// Sends AT+WIFISCAN and reads the whole reply: "+WIFISCAN: <len>|" + exactly <len> bytes + "OK", or a
// bare "OK" (no network). On success replaces t (stamped with the time); on ERROR, anything else or
// GUARD_MS without the end of the reply, leaves t as it was and returns false.
bool read(Source& src, Table& t);

// Whether a query string (after '?', or null) asks for a new scan: the parameter scan=1, exactly.
bool scanAsked(const char* query);

enum class Want { Cached, Scan };

// Whether a request scans or answers the last list. Normal mode: a scan when there is no list or it is
// CACHE_MS old. Setup mode (the setup network is up): only a request with ?scan=1, when "Scan again" is
// built in, and with the same age limit; a plain request never scans.
Want decide(const Table& t, uint32_t now, bool setupMode, bool scanParam, bool scanAgainBuilt);

#ifndef HOST_TEST
// Board side. bootScan: the setup-mode scan at boot, before the setup network starts (station mode
// first). Logs the result.
bool run(bool bootScan);
// The list for a request (scanning first if decide() says so).
const Table& get(uint32_t now, bool setupMode, bool scanParam);
#endif

}  // namespace scan

#include "scan.h"
#include <string.h>
#include <stdlib.h>

#ifndef HOST_TEST
#include "config.h"
#include "watchdog.h"
#include <WiFiS3.h>
#endif

namespace scan {
namespace {

constexpr size_t LINE_MAX = 128;  // a longer reply line is skipped (an SSID is 32 bytes at most)

Table scratch;  // the scan being read: the given table is replaced only when the reply is complete

bool digits(const char* s, size_t n, bool sign) {
  if (sign && n && *s == '-') { ++s; --n; }
  if (!n) return false;
  for (size_t i = 0; i < n; ++i)
    if (s[i] < '0' || s[i] > '9') return false;
  return true;
}

void sort(Table& t) {  // insertion sort, strongest first (at most MAX_NETS entries)
  for (uint8_t i = 1; i < t.count; ++i) {
    const Net n = t.nets[i];
    uint8_t j = i;
    for (; j > 0 && t.nets[j - 1].rssi < n.rssi; --j) t.nets[j] = t.nets[j - 1];
    t.nets[j] = n;
  }
}

// Waits for the next byte until the guard runs out (-1 then).
int next(Source& src, uint32_t start) {
  for (;;) {
    const int c = src.read();
    if (c >= 0) return c;
    if (src.ms() - start >= GUARD_MS) return -1;
  }
}

// Reads exactly the bytes of `want` ("OK\r\n", …); false on the first different byte or the guard.
bool expect(Source& src, uint32_t start, const char* want) {
  for (; *want; ++want)
    if (next(src, start) != (unsigned char)*want) return false;
  return true;
}

}  // namespace

void line(Table& t, const char* s) {
  // The last four " | " from the right: SSID | BSSID | RSSI | CHANNEL | SECURITY. An SSID may itself
  // contain " | ", so it is whatever comes before them.
  const size_t len = strlen(s);
  size_t sep[4];  // positions of the separators, from the right
  int found = 0;
  for (size_t i = len; i >= 3 && found < 4;) {
    if (s[i - 3] == ' ' && s[i - 2] == '|' && s[i - 1] == ' ') {
      sep[found++] = i - 3;
      i -= 3;
    } else {
      --i;
    }
  }
  if (found < 4) return;
  const size_t ssidLen = sep[3];
  const size_t bssidLen = sep[2] - (sep[3] + 3);
  const char*  rssi = s + sep[2] + 3;
  const size_t rssiLen = sep[1] - (sep[2] + 3);
  const char*  chan = s + sep[1] + 3;
  const size_t chanLen = sep[0] - (sep[1] + 3);
  const char*  sec = s + sep[0] + 3;
  if (ssidLen == 0 || ssidLen > 32 || bssidLen != 17 || !digits(rssi, rssiLen, true) || !digits(chan, chanLen, false) || !*sec)
    return;
  long r = strtol(rssi, nullptr, 10);
  if (r < -128) r = -128;
  if (r > 127) r = 127;

  Net n;
  memcpy(n.ssid, s, ssidLen);
  n.ssid[ssidLen] = 0;
  n.rssi = (int8_t)r;
  n.secure = strcmp(sec, "open") != 0;

  for (uint8_t i = 0; i < t.count; ++i) {
    if (strcmp(t.nets[i].ssid, n.ssid) != 0) continue;
    if (n.rssi > t.nets[i].rssi) {  // another access point of the same network, closer
      t.nets[i].rssi = n.rssi;
      t.nets[i].secure = n.secure;
      sort(t);
    }
    return;
  }
  if (t.count < MAX_NETS) {
    t.nets[t.count++] = n;
  } else if (n.rssi > t.nets[MAX_NETS - 1].rssi) {
    t.nets[MAX_NETS - 1] = n;  // the weakest goes
  } else {
    return;
  }
  sort(t);
}

bool read(Source& src, Table& t) {
  src.flushInput();  // stale bytes would be taken for the reply
  src.write("AT+WIFISCAN\r\n");
  const uint32_t start = src.ms();
  scratch.count = 0;

  int c;
  do c = next(src, start);
  while (c == '\r' || c == '\n');

  long want = 0;
  if (c == 'O') {  // a bare OK: no network found
    if (!expect(src, start, "K\r\n")) return false;
  } else if (c == '+') {
    if (!expect(src, start, "WIFISCAN: ")) return false;
    int digitsRead = 0;
    while ((c = next(src, start)) >= '0' && c <= '9' && digitsRead < 6) {
      want = want * 10 + (c - '0');
      ++digitsRead;
    }
    if (!digitsRead || c != '|') return false;

    // Exactly `want` bytes of lines, read to the end even when the table is full: what is left would
    // spoil the next AT command. An SSID may contain "\r\nOK\r\n": only the count ends the list.
    char   buf[LINE_MAX];
    size_t n = 0;
    bool   skipping = false;
    for (long i = 0; i < want; ++i) {
      if ((c = next(src, start)) < 0) return false;
      if (c == '\n') {
        if (n && buf[n - 1] == '\r') --n;
        buf[n] = 0;
        if (!skipping) line(scratch, buf);
        n = 0;
        skipping = false;
      } else if (n < LINE_MAX - 1) {
        buf[n++] = (char)c;
      } else {
        skipping = true;
      }
    }
    if (n && !skipping) {  // a last line without its \r\n
      buf[n] = 0;
      line(scratch, buf);
    }
    if (!expect(src, start, "OK\r\n")) return false;
  } else {
    return false;  // ERROR, or something that is not a scan reply
  }

  scratch.at = src.ms();
  scratch.valid = true;
  t = scratch;
  return true;
}

bool scanAsked(const char* q) {
  while (q && *q) {
    const char* end = strchr(q, '&');
    const size_t n = end ? (size_t)(end - q) : strlen(q);
    if (n == 6 && !strncmp(q, "scan=1", 6)) return true;
    q = end ? end + 1 : nullptr;
  }
  return false;
}

Want decide(const Table& t, uint32_t now, bool setupMode, bool scanParam, bool scanAgainBuilt) {
  const bool stale = !t.valid || now - t.at >= CACHE_MS;
  if (setupMode) return scanAgainBuilt && scanParam && stale ? Want::Scan : Want::Cached;
  return stale ? Want::Scan : Want::Cached;
}

#ifndef HOST_TEST
namespace {

Table table;

// The module's UART, which `modem` wraps (it keeps no input buffer of its own).
struct Uart : Source {
  int read() override {
    watchdog::heartbeat();
    return Serial2.available() ? Serial2.read() : -1;
  }
  void write(const char* s) override { Serial2.print(s); }
  void flushInput() override {
    while (Serial2.available()) Serial2.read();
  }
  uint32_t ms() override { return millis(); }
};

// Through the library, as readMac() in net.cpp: modem.write() reads its own OK.
void setMode(int mode) {
  std::string res;
  modem.write(std::string(PROMPT(_MODE)), res, "%s%d\r\n", CMD_WRITE(_MODE), mode);
}

}  // namespace

bool run(bool bootScan) {
  if (bootScan) setMode(1);  // after the setup page's Restart the module may still be in AP mode
  Uart uart;
  const uint32_t start = millis();
  const bool ok = read(uart, table);
  Serial.print("[scan] ");
  if (ok) {
    Serial.print(table.count);
    Serial.print(" networks in ");
  } else {
    Serial.print("failed after ");
  }
  Serial.print(millis() - start);
  Serial.println(" ms");
  return ok;
}

const Table& get(uint32_t now, bool setupMode, bool scanParam) {
  if (decide(table, now, setupMode, scanParam, SCAN_AGAIN) == Want::Scan) {
    run(false);
    if (setupMode) setMode(2);  // back to the setup network alone
  }
  return table;
}
#endif

}  // namespace scan

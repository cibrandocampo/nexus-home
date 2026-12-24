// Host test for the WiFi network list (scan::line, scan::read, scan::decide and its JSON).
// Run with ./run.sh
#include "../firmware/scan.h"
#include "../firmware/api.h"
#include <cstdio>
#include <cstdlib>
#include <string>

int pins[32];
uint32_t fakeMillis;

static int failures = 0;

#define CHECK(cond) \
  do { if (!(cond)) { printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond); ++failures; } } while (0)

// A reply as the module would send it after the command; bytes sent before the command are "stale".
struct FakeSource : scan::Source {
  std::string stale, reply, sent;
  size_t      pos = 0;
  bool        commanded = false;
  uint32_t    now = 0;
  uint32_t    step = 1;  // ms per read() with nothing to give
  int read() override {
    const std::string& s = commanded ? reply : stale;
    if (pos < s.size()) return (unsigned char)s[pos++];
    now += step;
    return -1;
  }
  void write(const char* s) override {
    sent += s;
    commanded = true;
    pos = 0;
  }
  void flushInput() override {
    if (!commanded) pos = stale.size();
  }
  uint32_t ms() override { return now; }
  size_t left() const { return (commanded ? reply.size() : stale.size()) - pos; }
};

static std::string fixture(const char* name) {
  std::string path = std::string("fixtures/") + name;
  FILE* f = fopen(path.c_str(), "rb");
  if (!f) {
    printf("FAIL cannot open %s\n", path.c_str());
    ++failures;
    return "";
  }
  std::string s;
  char buf[512];
  size_t n;
  while ((n = fread(buf, 1, sizeof buf, f)) > 0) s.append(buf, n);
  fclose(f);
  return s;
}

static std::string scanReply(const std::string& lines) {
  return "+WIFISCAN: " + std::to_string(lines.size()) + "|" + lines + "OK\r\n";
}

static std::string ap(const std::string& ssid, int rssi, const char* sec = "WPA2", const char* bssid = "02:00:00:00:00:01") {
  return ssid + " | " + bssid + " | " + std::to_string(rssi) + " | 6 | " + sec + "\r\n";
}

static scan::Table empty() {
  scan::Table t{};
  return t;
}

static bool has(const scan::Table& t, uint8_t i, const char* ssid, int rssi, bool secure) {
  return i < t.count && !strcmp(t.nets[i].ssid, ssid) && t.nets[i].rssi == rssi && t.nets[i].secure == secure;
}

static void fixtures() {
  scan::Table t = empty();
  FakeSource src;
  src.reply = fixture("wifiscan_station.txt");
  src.now = 5000;
  CHECK(scan::read(src, t));
  CHECK(src.sent == "AT+WIFISCAN\r\n");
  CHECK(src.left() == 0);
  CHECK(t.valid && t.at == 5000);
  CHECK(t.count == 5);  // 11 access points, 5 networks
  CHECK(has(t, 0, "net01", -72, true));
  CHECK(has(t, 1, "net02", -72, true));
  CHECK(has(t, 2, "net03", -73, true));
  CHECK(has(t, 3, "net04", -92, true));
  CHECK(has(t, 4, "net05", -96, true));

  scan::Table a = empty();
  FakeSource src2;
  src2.reply = fixture("wifiscan_ap.txt");
  CHECK(scan::read(src2, a));
  CHECK(a.count == 4);
  CHECK(has(a, 0, "net01", -73, true));
  CHECK(has(a, 1, "net02", -73, true));
  CHECK(has(a, 2, "net03", -73, true));
  CHECK(has(a, 3, "net04", -95, true));
}

static void lines() {
  scan::Table t = empty();
  scan::line(t, "home | 02:00:00:00:00:01 | -60 | 6");  // three fields after the SSID
  scan::line(t, "home | 02:00:00:00:00:1 | -60 | 6 | WPA2");  // BSSID 16
  scan::line(t, "home | 02:00:00:00:00:011 | -60 | 6 | WPA2");  // BSSID 18
  scan::line(t, " | 02:00:00:00:00:01 | -60 | 6 | WPA2");  // hidden network
  scan::line(t, "home | 02:00:00:00:00:01 | -6x | 6 | WPA2");  // RSSI not a number
  scan::line(t, "home | 02:00:00:00:00:01 | -60 | x | WPA2");  // channel not a number
  scan::line(t, "home | 02:00:00:00:00:01 | -60 | 6 | ");  // no security
  scan::line(t, "");
  CHECK(t.count == 0);

  const std::string s32(32, 'a'), s33(33, 'b');
  scan::line(t, (s33 + " | 02:00:00:00:00:01 | -50 | 6 | WPA2").c_str());
  CHECK(t.count == 0);
  scan::line(t, (s32 + " | 02:00:00:00:00:01 | -50 | 6 | WPA2").c_str());
  CHECK(has(t, 0, s32.c_str(), -50, true));

  scan::line(t, "a | b | 02:00:00:00:00:02 | -40 | 1 | WPA2");  // " | " inside the SSID
  CHECK(has(t, 0, "a | b", -40, true));

  scan::line(t, "guests | 02:00:00:00:00:03 | -70 | 11 | open");
  CHECK(has(t, 2, "guests", -70, false));
  scan::line(t, "guests | 02:00:00:00:00:04 | -80 | 1 | open");  // weaker repeater: ignored
  CHECK(t.count == 3 && has(t, 2, "guests", -70, false));
  scan::line(t, "guests | 02:00:00:00:00:05 | -45 | 1 | open");  // stronger: moves up
  CHECK(t.count == 3 && has(t, 0, "a | b", -40, true) && has(t, 1, "guests", -45, false) && has(t, 2, s32.c_str(), -50, true));

  scan::Table many = empty();
  for (int i = 0; i < 25; ++i) {  // -90, -89, … -66: the 20 strongest are -85 … -66
    char ssid[8];
    snprintf(ssid, sizeof ssid, "n%02d", i);
    scan::line(many, (std::string(ssid) + " | 02:00:00:00:00:01 | " + std::to_string(-90 + i) + " | 6 | WPA2").c_str());
  }
  CHECK(many.count == 20);
  CHECK(has(many, 0, "n24", -66, true));
  CHECK(has(many, 19, "n05", -85, true));
  for (uint8_t i = 1; i < many.count; ++i) CHECK(many.nets[i - 1].rssi >= many.nets[i].rssi);
  scan::line(many, "late | 02:00:00:00:00:01 | -95 | 6 | WPA2");  // weaker than all: not kept
  CHECK(many.count == 20 && has(many, 19, "n05", -85, true));
}

static void reads() {
  {  // bare OK: no network, success
    scan::Table t = empty();
    t.count = 1;
    FakeSource src;
    src.reply = "OK\r\n";
    src.now = 100;
    CHECK(scan::read(src, t));
    CHECK(t.valid && t.count == 0 && t.at == 100);
  }
  {  // a failed or running scan: 0 networks, success
    scan::Table t = empty();
    FakeSource src;
    src.reply = "+WIFISCAN: 0|OK\r\n";
    CHECK(scan::read(src, t));
    CHECK(t.valid && t.count == 0 && src.left() == 0);
  }
  {  // stale OK and junk from before the command are dropped, not taken for the reply
    scan::Table t = empty();
    FakeSource src;
    src.stale = "OK\r\njunk";
    src.reply = scanReply(ap("home", -60));
    CHECK(scan::read(src, t));
    CHECK(t.count == 1 && has(t, 0, "home", -60, true));
  }
  {  // "\r\nOK\r\n" inside an SSID does not end the reply: the count does
    scan::Table t = empty();
    FakeSource src;
    src.reply = scanReply(ap("x\r\nOK\r\ny", -60) + ap("after", -70));
    CHECK(scan::read(src, t));
    CHECK(src.left() == 0);
    // The SSID's pieces read as lines: "x" and "OK" are not networks, "y | …" is; "after" is still read.
    CHECK(t.count == 2 && has(t, 0, "y", -60, true) && has(t, 1, "after", -70, true));
  }
  {  // ERROR: failure, the old list stays
    scan::Table t = empty();
    t.count = 1;
    t.valid = true;
    t.at = 7;
    strcpy(t.nets[0].ssid, "old");
    FakeSource src;
    src.reply = "ERROR\r\n";
    CHECK(!scan::read(src, t));
    CHECK(t.valid && t.count == 1 && t.at == 7 && !strcmp(t.nets[0].ssid, "old"));
  }
  {  // a 200-byte line is skipped, the next one parsed
    scan::Table t = empty();
    FakeSource src;
    src.reply = scanReply(std::string(200, 'z') + "\r\n" + ap("next", -55));
    CHECK(scan::read(src, t));
    CHECK(t.count == 1 && has(t, 0, "next", -55, true));
  }
  {  // the last line inside <len> without its \r\n is still a network
    scan::Table t = empty();
    std::string body = ap("first", -50);
    body += "last | 02:00:00:00:00:02 | -70 | 1 | open";
    FakeSource src;
    src.reply = scanReply(body);
    CHECK(scan::read(src, t));
    CHECK(t.count == 2 && has(t, 0, "first", -50, true) && has(t, 1, "last", -70, false) && src.left() == 0);
  }
  {  // … unless it is longer than the line buffer: skipped
    scan::Table t = empty();
    FakeSource src;
    src.reply = scanReply(ap("first", -50) + std::string(150, 'z') + " | 02:00:00:00:00:02 | -70 | 1 | open");
    CHECK(scan::read(src, t));
    CHECK(t.count == 1 && has(t, 0, "first", -50, true) && src.left() == 0);
  }
  {  // more than 20 networks: the whole <len> is read, nothing left behind
    scan::Table t = empty();
    std::string body;
    for (int i = 0; i < 30; ++i) body += ap("net" + std::to_string(i), -40 - i);
    FakeSource src;
    src.reply = scanReply(body);
    CHECK(scan::read(src, t));
    CHECK(t.count == 20 && src.left() == 0);
  }
  {  // <len> larger than what arrives: failure once the guard passes, old list kept
    scan::Table t = empty();
    FakeSource src;
    const std::string body = ap("home", -60);
    src.reply = "+WIFISCAN: " + std::to_string(body.size() + 50) + "|" + body;
    CHECK(!scan::read(src, t));
    CHECK(!t.valid && t.count == 0);
    CHECK(src.now >= scan::GUARD_MS && src.now < scan::GUARD_MS + 10);
  }
  {  // nothing at all: the guard ends it
    scan::Table t = empty();
    FakeSource src;
    CHECK(!scan::read(src, t));
    CHECK(src.now >= scan::GUARD_MS);
  }
  {  // a reply that is not a scan reply
    scan::Table t = empty();
    FakeSource src;
    src.reply = "+WIFIMODE: 1\r\nOK\r\n";
    CHECK(!scan::read(src, t));
  }
  {  // no OK after the counted bytes
    scan::Table t = empty();
    FakeSource src;
    src.reply = "+WIFISCAN: " + std::to_string(ap("a", -1).size()) + "|" + ap("a", -1) + "ERROR\r\n";
    CHECK(!scan::read(src, t));
  }
}

static void decisions() {
  using scan::Want;
  scan::Table t = empty();
  CHECK(scan::decide(t, 1000, false, false, true) == Want::Scan);  // never scanned
  t.valid = true;
  t.at = 1000;
  CHECK(scan::decide(t, 1000, false, false, false) == Want::Cached);
  CHECK(scan::decide(t, 10999, false, true, false) == Want::Cached);  // scan=1 ignored in normal mode
  CHECK(scan::decide(t, 11000, false, false, false) == Want::Scan);
  t.at = 0xFFFFF000;  // millis() wrapped
  CHECK(scan::decide(t, 0x1000, false, false, false) == Want::Cached);
  CHECK(scan::decide(t, 0x2000 + 10000, false, false, false) == Want::Scan);

  scan::Table s = empty();  // setup mode, boot scan failed
  CHECK(scan::decide(s, 50000, true, false, true) == Want::Cached);
  CHECK(scan::decide(s, 50000, true, true, false) == Want::Cached);
  CHECK(scan::decide(s, 50000, true, true, true) == Want::Scan);
  s.valid = true;
  s.at = 1000;
  CHECK(scan::decide(s, 50000, true, false, true) == Want::Cached);  // a plain GET never scans
  CHECK(scan::decide(s, 5000, true, true, true) == Want::Cached);    // within 10 s
  CHECK(scan::decide(s, 11000, true, true, true) == Want::Scan);
  CHECK(scan::decide(s, 11000, true, true, false) == Want::Cached);  // no "Scan again" built in
}

// The answer as http.cpp sends it: every part must fit its room, with a comma.
static size_t networksJson(char* out, size_t n, const scan::Table& t, uint32_t now, uint32_t date) {
  std::string all = "{\"networks\":[";
  char part[api::NETWORK_PART];
  for (int i = 0; i < t.count; ++i) {
    CHECK(api::networkJson(part, sizeof part, t.nets[i]) + 1 < sizeof part);
    all += (i ? "," : "") + std::string(part);
  }
  CHECK(api::networksTailJson(part, sizeof part, t, now, date) < sizeof part);
  all += part;
  CHECK(all.size() < n);
  return all.copy(out, n);
}

static void json() {
  static char out[8192];
  scan::Table t = empty();
  size_t n = networksJson(out, sizeof out, t, 1000, 0);
  CHECK(std::string(out, n) == "{\"networks\":[],\"age_s\":null,\"scanned_at\":null}");
  n = networksJson(out, sizeof out, t, 1000, 1798045200);  // the date is known, the scan never was
  CHECK(std::string(out, n) == "{\"networks\":[],\"age_s\":null,\"scanned_at\":null}");

  scan::line(t, "q\"b\\s | 02:00:00:00:00:01 | -50 | 6 | WPA2");
  scan::line(t, "tab\there | 02:00:00:00:00:02 | -60 | 6 | open");
  t.valid = true;
  t.at = 1000;
  n = networksJson(out, sizeof out, t, 4500, 1798045200);
  CHECK(std::string(out, n) ==
        "{\"networks\":[{\"ssid\":\"q\\\"b\\\\s\",\"rssi\":-50,\"secure\":true},"
        "{\"ssid\":\"tab\\u0009here\",\"rssi\":-60,\"secure\":false}],\"age_s\":3,\"scanned_at\":\"2026-12-23T16:59:57Z\"}");

  scan::Table worst = empty();  // 20 SSIDs of 32 control characters (each written as \u00XX), the largest answer
  for (int i = 0; i < 20; ++i) {
    std::string s(31, '\x01');
    s += (char)('a' + i);
    scan::line(worst, (s + " | 02:00:00:00:00:01 | -50 | 6 | WPA2").c_str());
  }
  worst.valid = true;
  CHECK(worst.count == 20);
  n = networksJson(out, sizeof out, worst, 0, 4102444799u);
  CHECK(n < sizeof out && out[n - 1] == '}');
  CHECK(std::string(out, n).find("\"age_s\":0,\"scanned_at\":\"2099-12-31T23:59:59Z\"}") != std::string::npos);
  size_t entries = 0;
  for (size_t p = 0; (p = std::string(out, n).find("\"rssi\":", p)) != std::string::npos; ++p) ++entries;
  CHECK(entries == 20);
  size_t escaped = 0;  // no name cut: 31 control characters in each
  for (size_t p = 0; (p = std::string(out, n).find("\\u0001", p)) != std::string::npos; ++p) ++escaped;
  CHECK(escaped == 20 * 31);
}

static void query() {
  CHECK(!scan::scanAsked(nullptr));
  CHECK(!scan::scanAsked(""));
  CHECK(scan::scanAsked("scan=1"));
  CHECK(scan::scanAsked("a=2&scan=1"));
  CHECK(scan::scanAsked("scan=1&a=2"));
  CHECK(!scan::scanAsked("scan=10"));
  CHECK(!scan::scanAsked("a=2&scan=10"));
  CHECK(!scan::scanAsked("xscan=1"));
  CHECK(!scan::scanAsked("scan=0"));
  CHECK(!scan::scanAsked("scan"));
}

int main() {
  fixtures();
  lines();
  reads();
  decisions();
  json();
  query();
  printf(failures ? "scan: %d FAILED\n" : "scan: all tests passed\n", failures);
  return failures ? EXIT_FAILURE : EXIT_SUCCESS;
}

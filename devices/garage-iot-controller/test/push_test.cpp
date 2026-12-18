// Host test for the state push (push::loop). Run with ./run.sh
#include "../firmware/push.h"
#include "../firmware/display.h"
#include "../firmware/garage.h"
#include "../firmware/net.h"
#include "../firmware/settings.h"
#include <WiFiS3.h>
#include <cstdio>
#include <string>

int pins[32];
uint32_t fakeMillis;

// The network as push.cpp sees it.
static net::Mode netMode = net::Mode::Station;
static bool netUp = true;
namespace net {
Mode mode() { return netMode; }
bool connected() { return netUp; }
int rssi() { return -60; }
const char* ssid() { return netUp ? "home" : ""; }
const char* ip() { return netUp ? "10.1.3.50" : "0.0.0.0"; }
const char* deviceId() { return "garage-abcdef"; }
}  // namespace net
namespace display {
bool enabled() { return true; }
}  // namespace display

static int failures = 0;

#define CHECK(cond) \
  do { if (!(cond)) { printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond); ++failures; } } while (0)

static const char* URL = "http://10.1.2.5:8000/api/devices/push/718703d4ab266018";
static const char* TOKEN = "s3cr3t-token-123";

static void configure(const char* url, const char* token) {
  settings::Data d = settings::get();
  strcpy(d.hubUrl, url);
  strcpy(d.token, token);
  CHECK(settings::save(d));
}

static void server(bool refuse, const char* answer = "HTTP/1.1 204 No Content\r\n\r\n") {
  const int connects = fakeNet.connects, writes = fakeNet.writes, stops = fakeNet.stops;
  fakeNet.refuse = refuse;
  fakeNet.answer = answer;
  fakeNet.connectMs = 0;
  fakeNet.answerMs = 0;
  fakeNet.sent.clear();
  fakeNet.connects = connects;  // counted over the whole test, read as differences
  fakeNet.writes = writes;
  fakeNet.stops = stops;
}

static void fresh() {
  push::testReset();
  fakeNet = FakeNet{};
  netMode = net::Mode::Station;
  netUp = true;
  configure(URL, TOKEN);
  server(false);
}

static bool is(const char* got, const char* want) { return strcmp(got, want) == 0; }
static void change() { garage::lightToggle(); }  // any change raises rev

// Runs the loop once and says whether it pushed.
static bool step() {
  const int before = fakeNet.connects;
  push::loop();
  return fakeNet.connects != before;
}

static std::string bodyOf(const std::string& req) {
  const size_t p = req.find("\r\n\r\n");
  return p == std::string::npos ? "" : req.substr(p + 4);
}

int main() {
  garage::begin();
  settings::begin();

  // backoffS: 5, 10, 20, 40, then 60 s.
  {
    const uint32_t want[] = {0, 5, 10, 20, 40, 60, 60};
    for (uint32_t f = 0; f < 7; ++f) CHECK(push::backoffS(f) == want[f]);
    CHECK(push::backoffS(65535) == 60);
  }

  // A push: the whole request in one write, the exact /state as its state, the socket freed.
  {
    fresh();
    CHECK(step());
    CHECK(fakeNet.writes == 1);
    CHECK(fakeNet.stops == 1 && fakeNet.openSockets == 0);
    CHECK(fakeNet.timeoutMs == push::CONNECT_TIMEOUT_MS);
    CHECK(fakeNet.waitAtConnect == (size_t)push::CONNECT_WAIT_MS);  // not the modem's 10 s
    CHECK(modem.wait == MODEM_TIMEOUT);                           // restored after the connect
    const std::string& r = fakeNet.sent;
    CHECK(r.rfind("POST /api/devices/push/718703d4ab266018 HTTP/1.1\r\n", 0) == 0);
    CHECK(r.find("\r\nHost: 10.1.2.5\r\n") != std::string::npos);
    CHECK(r.find("\r\nAuthorization: Bearer s3cr3t-token-123\r\n") != std::string::npos);
    CHECK(r.find("\r\nContent-Type: application/json\r\n") != std::string::npos);
    CHECK(r.find("\r\nConnection: close\r\n") != std::string::npos);
    const std::string body = bodyOf(r);
    char length[40];
    snprintf(length, sizeof length, "\r\nContent-Length: %zu\r\n", body.size());
    CHECK(r.find(length) != std::string::npos);
    char state[1024];
    api::stateJson(state, sizeof state, garage::state(), true, {"10.1.3.50", -60, "home"}, {"off", 0});
    CHECK(body == std::string("{\"device_id\":\"garage-abcdef\",\"state\":") + state + "}");
    CHECK(is(push::status().state, "ok") && push::status().fails == 0);

    // Nothing new: nothing sent, however long it waits.
    for (int i = 0; i < 100; ++i) {
      fakeMillis += 1000;
      CHECK(!step());
    }
    // A change: pushed at once.
    change();
    CHECK(step());
    CHECK(bodyOf(fakeNet.sent).find("\"push\":{\"state\":\"ok\",\"fails\":0}") != std::string::npos);
    CHECK(!step());
  }

  // The port defaults to 80.
  {
    fresh();
    configure("http://10.1.2.5/push", TOKEN);
    CHECK(step());
    CHECK(fakeNet.sent.rfind("POST /push HTTP/1.1\r\nHost: 10.1.2.5\r\n", 0) == 0);
  }

  // Any 2xx is a success: the platform answers 202 to pushes it ignores during an update.
  {
    fresh();
    server(false, "HTTP/1.1 202 Accepted\r\n\r\n");
    CHECK(step());
    CHECK(is(push::status().state, "ok"));
    CHECK(!step());
  }

  // Off: nothing to push to, or no way to. No connection is tried.
  {
    struct Case { const char* url; const char* token; net::Mode mode; bool up; };
    const Case cases[] = {
        {"", TOKEN, net::Mode::Station, true},                 // no hub URL
        {URL, "", net::Mode::Station, true},                   // no token
        {URL, TOKEN, net::Mode::Station, false},               // WiFi down
        {URL, TOKEN, net::Mode::Setup, true},                  // setup mode: connected() is true there too
        {URL, TOKEN, net::Mode::Unconfigured, false},          // no network stored
    };
    for (const Case& c : cases) {
      fresh();
      configure(c.url, c.token);
      netMode = c.mode;
      netUp = c.up;
      change();
      for (int i = 0; i < 3; ++i) CHECK(!step());
      CHECK(is(push::status().state, "off") && push::status().fails == 0);
      CHECK(fakeNet.connects == 0);
    }
    // Back on: pushed at once.
    netMode = net::Mode::Station;
    netUp = true;
    configure(URL, TOKEN);
    CHECK(step());
  }

  // Failures: refused, an HTTP error, no answer. The socket is freed on every path, the attempt is
  // bounded, the current state is retried after the back-off.
  {
    struct Case { bool refuse; const char* answer; uint32_t connectMs; uint32_t answerMs; };
    const Case cases[] = {
        {true, "", 0, 0},                                                       // refused
        {true, "", (uint32_t)push::CONNECT_WAIT_MS, 0},                         // connect timeout
        {false, "HTTP/1.1 500 Internal Server Error\r\n\r\n", 0, 0},            // server error
        {false, "HTTP/1.1 401 Unauthorized\r\n\r\n", 0, 0},                     // wrong token
        {false, "HTTP/1.1 204 No Content\r\n\r\n", 0, 5000},                    // answers after 5 s
        {false, "", 0, 0},                                                      // closes at once
        {false, "garbage\r\n", 0, 0},                                           // not HTTP
    };
    for (const Case& c : cases) {
      fresh();
      server(c.refuse, c.answer);
      fakeNet.connectMs = c.connectMs;
      fakeNet.answerMs = c.answerMs;
      const uint32_t t0 = fakeMillis;
      CHECK(step());
      CHECK(fakeMillis - t0 <= (uint32_t)push::CONNECT_WAIT_MS + 10);  // bounded, whatever the server does
      CHECK(fakeNet.stops == 1 && fakeNet.openSockets == 0);
      CHECK(fakeNet.writes == (c.refuse ? 0 : 1));
      CHECK(is(push::status().state, "failing") && push::status().fails == 1);
    }

    // Back-off 5, 10, 20, 40, 60, 60 s; the rev does not change, the state is retried anyway.
    fresh();
    server(true);
    CHECK(step());
    const uint32_t waits[] = {5, 10, 20, 40, 60, 60};
    for (uint32_t w : waits) {
      fakeMillis += w * 1000 - 1;
      CHECK(!step());
      fakeMillis += 1;
      CHECK(step());
    }
    CHECK(push::status().fails == 7);
    CHECK(fakeNet.openSockets == 0);  // no socket left behind after many failures

    // Three changes during the back-off: one push after it, with the latest state.
    for (int i = 0; i < 3; ++i) {
      change();
      CHECK(!step());
    }
    server(false);
    fakeMillis += 60000;
    CHECK(step());
    char rev[32];
    snprintf(rev, sizeof rev, "\"state\":{\"rev\":%lu,", (unsigned long)garage::rev());
    CHECK(bodyOf(fakeNet.sent).find(rev) != std::string::npos);
    CHECK(bodyOf(fakeNet.sent).find("\"push\":{\"state\":\"failing\",\"fails\":7}") != std::string::npos);
    CHECK(is(push::status().state, "ok") && push::status().fails == 0);  // reset on success
    CHECK(!step());
  }

  // fails saturates at 65535.
  {
    fresh();
    server(true);
    for (int i = 0; i < 65540; ++i) {
      fakeMillis += 60000;
      push::loop();
    }
    CHECK(push::status().fails == 65535);
    CHECK(fakeNet.openSockets == 0);
  }

  // A new target (the platform taking the board over, a new token) is pushed to at once, without
  // waiting for the back-off of the old one.
  {
    fresh();
    server(true);
    CHECK(step());
    CHECK(step() == false);
    server(false);
    configure("http://10.1.2.6:8000/api/devices/push/0123456789abcdef", TOKEN);
    CHECK(step());
    CHECK(fakeNet.sent.find("Host: 10.1.2.6\r\n") != std::string::npos);
    CHECK(is(push::status().state, "ok"));
    configure("http://10.1.2.6:8000/api/devices/push/0123456789abcdef", "another-token-456");
    CHECK(step());
  }

  if (failures) {
    printf("push: %d failure(s)\n", failures);
    return 1;
  }
  printf("push: all tests passed\n");
  return 0;
}

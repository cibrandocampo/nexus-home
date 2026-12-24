#include "push.h"
#include "display.h"
#include "garage.h"
#include "net.h"
#include "settings.h"
#include "watchdog.h"
#include <WiFiS3.h>

namespace push {
namespace {

enum class State : uint8_t { Off, Ok, Failing };

State    st = State::Off;
uint32_t fails = 0;       // consecutive failures, saturating
bool     pushed = false;  // a push to the current target succeeded since it was set
uint32_t pushedRev = 0;   // the rev of that push
uint32_t lastTry = 0;     // millis() of the last attempt
uint32_t target = 0;      // hash of hub_url and token: a new target is pushed to at once

// One long-lived client, stopped on every path: a failed connect() keeps its module socket until
// stop() (WiFiS3 1.6.0; ~WiFiClient() does not free it, and the module has 8).
WiFiClient client;

// The whole request, built in one buffer and sent with one write (each write is a modem command that
// may wait up to 10 s). The body is written first, after room for the headers, then moved up to them.
constexpr size_t HEAD_MAX = 352;  // request line (path < 96), Host, Authorization (token < 65) and the rest
char req[HEAD_MAX + BODY_MAX];

const char* name(State s) { return s == State::Ok ? "ok" : s == State::Failing ? "failing" : "off"; }

void set(State s) {
  if (s == st) return;
  st = s;
  Serial.print("[push] ");
  Serial.print(name(s));
  if (s == State::Failing) {
    Serial.print(" (");
    Serial.print(fails);
    Serial.print(")");
  }
  Serial.println();
}

uint32_t hash(uint32_t h, const char* s) {  // FNV-1a
  for (; *s; ++s) h = (h ^ (uint8_t)*s) * 16777619u;
  return h;
}

// The live state, as GET /state answers it.
size_t stateJson(char* out, size_t n) {
  const api::Network wifi{net::ip(), net::rssi(), net::ssid()};
  return api::stateJson(out, n, garage::state(), display::enabled(), wifi, status());
}

// One push of the current state: true when the platform answered 2xx.
bool send(const char* url, const char* token) {
  const uint32_t started = millis();
  // url is http://<IPv4>[:port]/path (settings::validHubUrl).
  const char* h = url + 7;
  const char* slash = strchr(h, '/');
  const char* colon = (const char*)memchr(h, ':', slash - h);
  char host[16];
  const size_t hostLen = (colon ? colon : slash) - h;
  memcpy(host, h, hostLen);
  host[hostLen] = 0;
  const uint16_t port = colon ? (uint16_t)atoi(colon + 1) : 80;

  char* body = req + HEAD_MAX;
  const size_t room = sizeof req - HEAD_MAX;
  int len = snprintf(body, room, "{\"device_id\":\"%s\",\"state\":", net::deviceId());
  len += stateJson(body + len, room - len);
  if ((size_t)len + 2 > room) return false;  // cannot happen with the state's bounded fields
  body[len++] = '}';
  body[len] = 0;
  const int head = snprintf(req, HEAD_MAX,
                            "POST %s HTTP/1.1\r\nHost: %s\r\nContent-Type: application/json\r\n"
                            "Authorization: Bearer %s\r\nContent-Length: %d\r\nConnection: close\r\n\r\n",
                            slash, host, token, len);
  if (head < 0 || (size_t)head >= HEAD_MAX) return false;
  memmove(req + head, body, len);

  client.setConnectionTimeout(CONNECT_TIMEOUT_MS);
  watchdog::heartbeat();
  // WiFiS3 1.6.0 does not recognise the module's "ERROR" answer, so a failed connect would wait for the
  // whole modem timeout (10 s): cut to the module's own limit plus a margin, as fwupdate.cpp does.
  modem.timeout(CONNECT_WAIT_MS);
  const bool connected = client.connect(host, port);
  modem.timeout(MODEM_TIMEOUT);
  if (!connected) {
    client.stop();
    return false;
  }
  client.write((const uint8_t*)req, (size_t)(head + len));
  // The status line, "HTTP/1.1 2xx ...", within ANSWER_MS of the start.
  char line[16];
  size_t n = 0;
  while (millis() - started < ANSWER_MS && n < sizeof line - 1) {
    watchdog::heartbeat();
    if (client.available() <= 0) {
      if (!client.connected()) break;
      delay(5);
      continue;
    }
    const int ch = client.read();
    if (ch < 0 || ch == '\n') break;
    line[n++] = (char)ch;
  }
  line[n] = 0;
  client.stop();
  const char* sp = strchr(line, ' ');
  return strncmp(line, "HTTP/1.", 7) == 0 && sp && sp[1] == '2';
}

}  // namespace

uint32_t backoffS(uint32_t f) {
  if (f == 0) return 0;
  return f > 4 ? BACKOFF_MAX_S : (5u << (f - 1));
}

api::Push status() { return {name(st), fails}; }

void loop() {
  const settings::Data& d = settings::get();
  // Nothing to push to, or no way to: off, and a fresh start when it comes back.
  if (!d.hubUrl[0] || !d.token[0] || net::mode() != net::Mode::Station || !net::connected()) {
    fails = 0;
    pushed = false;
    return set(State::Off);
  }
  const uint32_t t = hash(hash(2166136261u, d.hubUrl), d.token);
  if (t != target) {  // another platform, or another token: push to it at once
    target = t;
    pushed = false;
    fails = 0;
  }
  if (pushed && st == State::Ok && garage::rev() == pushedRev) return;  // nothing new
  if (st == State::Failing && millis() - lastTry < backoffS(fails) * 1000) return;  // changes wait

  lastTry = millis();
  const uint32_t rev = garage::rev();  // the state sent is built now: changes meanwhile are folded in
  if (send(d.hubUrl, d.token)) {
    pushed = true;
    pushedRev = rev;
    fails = 0;
    set(State::Ok);
  } else {
    if (fails < 65535) ++fails;
    set(State::Failing);
  }
}

#ifdef HOST_TEST
void testReset() {
  st = State::Off;
  fails = 0;
  pushed = false;
  pushedRev = 0;
  lastTry = 0;
  target = 0;
}
#endif

}  // namespace push

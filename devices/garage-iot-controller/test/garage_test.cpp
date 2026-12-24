// Host test for the door/light state machine. Run with ./run.sh
#include "../firmware/config.h"
#include "../firmware/garage.h"
#include "../firmware/push.h"
#include "../firmware/watchdog.h"
#include "../firmware/settings.h"
#include "../firmware/json.h"
#include "../firmware/api.h"
#include <cctype>
#include <initializer_list>
#include <cstdio>
#include <cstdlib>

int pins[32];
uint32_t fakeMillis;

using namespace garage;
static int failures = 0;

#define CHECK(cond) \
  do { if (!(cond)) { printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond); ++failures; } } while (0)

static void run(uint32_t ms) { for (uint32_t i = 0; i < ms / 10; ++i) tick(); }
static void sensor(bool closed) { pins[cfg::PIN_DOOR_SENSOR] = (closed == cfg::DOOR_SENSOR_ACTIVE_LOW) ? LOW : HIGH; }
static void night(bool n) { pins[cfg::PIN_LIGHT_LEVEL] = n ? 900 : 100; }  // read by begin()
static void button(bool pressed) { pins[cfg::PIN_BUTTON] = (pressed == cfg::BUTTON_ACTIVE_LOW) ? LOW : HIGH; }
static void press() { button(true); run(100); button(false); run(100); }
// The newest entries, newest first; how many there were.
static size_t recent(LogEntry* out, size_t max) {
  size_t n = 0;
  while (n < max && entry(lastSeq() - n, out[n])) ++n;
  return n;
}

static bool lastIs(Event e, Source src, Reason why) {
  LogEntry x;
  return recent(&x, 1) == 1 && x.event == e && x.source == src && x.reason == why;
}
// A small strict JSON checker (objects, arrays, strings with escapes, numbers, true/false/null).
static const char* jsonValue(const char* p);
static const char* jsonSpace(const char* p) { while (*p == ' ' || *p == '\n' || *p == '\r' || *p == '\t') ++p; return p; }
static const char* jsonString(const char* p) {
  if (*p++ != '"') return nullptr;
  while (*p != '"') {
    if ((unsigned char)*p < 0x20) return nullptr;
    if (*p == '\\') {
      ++p;
      if (*p == 'u') {
        for (int i = 1; i <= 4; ++i) if (!isxdigit((unsigned char)p[i])) return nullptr;
        p += 4;
      } else if (!strchr("\"\\/bfnrt", *p) || !*p) {
        return nullptr;
      }
    }
    ++p;
  }
  return p + 1;
}
static const char* jsonValue(const char* p) {
  p = jsonSpace(p);
  if (*p == '{' || *p == '[') {
    const char close = *p == '{' ? '}' : ']';
    const bool object = *p == '{';
    p = jsonSpace(p + 1);
    if (*p == close) return p + 1;
    for (;;) {
      if (object) {
        if (!(p = jsonString(jsonSpace(p)))) return nullptr;
        p = jsonSpace(p);
        if (*p++ != ':') return nullptr;
      }
      if (!(p = jsonValue(p))) return nullptr;
      p = jsonSpace(p);
      if (*p == close) return p + 1;
      if (*p++ != ',') return nullptr;
    }
  }
  if (*p == '"') return jsonString(p);
  for (const char* w : {"true", "false", "null"})
    if (!strncmp(p, w, strlen(w))) return p + strlen(w);
  const char* s = p;
  if (*p == '-') ++p;
  if (!isdigit((unsigned char)*p)) return nullptr;
  while (isdigit((unsigned char)*p) || *p == '.' || *p == 'e' || *p == 'E' || *p == '+' || *p == '-') ++p;
  return p > s ? p : nullptr;
}
static bool jsonValid(const char* s) {
  const char* end = jsonValue(s);
  return end && *jsonSpace(end) == 0;
}

static void boot(bool closed, bool isNight) {
  memset(pins, 0, sizeof pins);
  button(false);
  sensor(closed);
  night(isNight);
  begin();
}

int main() {
  // Open and close through the API, by day.
  boot(true, false);
  CHECK(state().door == Door::Closed);
  CHECK(doorClose() == Cmd::Noop);
  CHECK(doorOpen() == Cmd::Ok);
  CHECK(pins[cfg::PIN_RELAY_DOOR] == HIGH);
  CHECK(state().door == Door::Opening);
  CHECK(doorOpen() == Cmd::Noop);
  CHECK(doorClose() == Cmd::Busy);
  run(cfg::DOOR_PULSE_MS);
  CHECK(pins[cfg::PIN_RELAY_DOOR] == LOW);
  CHECK(!state().light);  // daytime: no auto light
  sensor(false);
  run(cfg::DOOR_TRAVEL_MS);
  CHECK(state().door == Door::Open);
  CHECK(pins[LED_BUILTIN] == HIGH);
  CHECK(doorOpen() == Cmd::Noop);
  CHECK(doorClose() == Cmd::Ok);
  CHECK(state().door == Door::Closing);
  run(8000);
  sensor(true);
  run(200);
  CHECK(state().door == Door::Closed);
  CHECK(state().doorSource == Source::Api);

  // Door that does not move goes back to closed.
  boot(true, false);
  doorOpen();
  run(cfg::DOOR_TRAVEL_MS - 100);
  CHECK(state().door == Door::Opening);
  run(200);
  CHECK(state().door == Door::Closed);

  // Door that never reaches the sensor ends up open, with the close reported as failed.
  boot(false, false);
  CHECK(state().door == Door::Open && !state().closeFailed);
  CHECK(doorClose() == Cmd::Ok);
  run(cfg::DOOR_CLOSE_TIMEOUT_MS - 100);
  CHECK(state().door == Door::Closing && !state().closeFailed);
  run(200);
  CHECK(state().door == Door::Open && state().closeFailed);
  LogEntry last;
  CHECK(recent(&last, 1) == 1 && last.event == Event::CloseFailed && last.source == Source::Api);
  // Cleared when the sensor finally reports closed (closed by hand, or late).
  sensor(true);
  run(200);
  CHECK(state().door == Door::Closed && !state().closeFailed);

  // Cleared by a new pulse, and judged again on the next close.
  boot(false, false);
  doorClose();
  run(cfg::DOOR_CLOSE_TIMEOUT_MS + 100);
  CHECK(state().closeFailed);
  CHECK(doorClose() == Cmd::Ok);
  CHECK(state().door == Door::Closing && !state().closeFailed);

  // A slow close (opener recalibrating, 30 s) is not a failure.
  boot(false, false);
  doorClose();
  run(30000);
  sensor(true);
  run(200);
  CHECK(state().door == Door::Closed && !state().closeFailed);

  // Stopping a close on purpose is not a failure.
  boot(false, false);
  doorClose();
  run(5000);
  CHECK(doorStop() == Cmd::Ok);
  run(cfg::DOOR_CLOSE_TIMEOUT_MS + 100);
  CHECK(state().door == Door::Open && !state().closeFailed);

  // Close from the push button that fails: reported with the button as source.
  boot(false, false);
  press();
  CHECK(state().door == Door::Closing);
  run(cfg::DOOR_CLOSE_TIMEOUT_MS);
  CHECK(state().closeFailed);
  CHECK(recent(&last, 1) == 1 && last.event == Event::CloseFailed && last.source == Source::Button);

  // Physical button at night: opens and turns the light on with a timer.
  boot(true, true);
  press();
  CHECK(state().door == Door::Opening);
  CHECK(state().doorSource == Source::Button);
  CHECK(state().light && state().lightTimed);
  CHECK(pins[cfg::PIN_RELAY_LIGHT] == HIGH);
  run(cfg::LIGHT_DEFAULT_S * 1000);
  CHECK(!state().light);
  CHECK(pins[cfg::PIN_RELAY_LIGHT] == LOW);

  // Stop while moving, and pulse rate limit.
  boot(true, false);
  doorOpen();
  CHECK(doorStop() == Cmd::Ok);  // inside the pulse gap: the stop pulse waits for the gap to end
  CHECK(state().door == Door::Opening);
  CHECK(doorOpen() == Cmd::Busy);  // a stop is pending
  sensor(false);
  run(1300);
  CHECK(state().door == Door::Open && state().stopped == Dir::Up);
  CHECK(lastIs(Event::DoorOpen, Source::Api, Reason::Stopped));
  run(2000);
  doorOpen();  // stopped going up: three pulses
  run(1300);  // second pulse sent: stopped
  run(1300);  // third: opening again
  CHECK(state().door == Door::Opening);
  run(1300);
  CHECK(doorStop() == Cmd::Ok);
  CHECK(state().door == Door::Open);
  run(2000);
  CHECK(doorStop() == Cmd::Noop);

  // A stop right after the first pulse of a reversal: the remaining pulses are dropped and the stop
  // pulse is sent when the gap ends, so the door ends still instead of running the wrong way.
  doorClose();  // stopped going up (above): one pulse closes
  run(3000);
  doorStop();
  run(2000);
  CHECK(state().stopped == Dir::Down);
  CHECK(doorClose() == Cmd::Ok && state().door == Door::Opening);  // first pulse: the wrong way
  run(300);
  CHECK(doorStop() == Cmd::Ok);
  run(1000);
  CHECK(state().door == Door::Open && state().stopped == Dir::Up);
  CHECK(lastIs(Event::DoorOpen, Source::Api, Reason::Stopped));
  run(3000);
  CHECK(state().door == Door::Open);  // nothing else sent

  // Opened without the board (by hand) at night: detected through the sensor.
  boot(true, true);
  sensor(false);
  run(200);
  CHECK(state().door == Door::Opening);
  CHECK(state().doorSource == Source::Sensor);
  CHECK(state().light);
  CHECK(pins[cfg::PIN_RELAY_DOOR] == LOW);

  // Light: manual timer, no timer, off, and auto light does not shorten a manual hold.
  boot(true, true);
  lightOn(30);
  CHECK(state().lightRemainingS == 30);
  run(29000);
  CHECK(state().light);
  run(1100);
  CHECK(!state().light);
  CHECK(lightOff() == Cmd::Noop);
  CHECK(lightOn(0) == Cmd::Ok);
  run(600000);
  CHECK(state().light && !state().lightTimed);
  const uint32_t revHeld = state().rev;
  CHECK(lightOn(0) == Cmd::Noop);  // already on without a timer
  CHECK(state().rev == revHeld);
  doorOpen();
  CHECK(state().light && !state().lightTimed);
  CHECK(lightOff() == Cmd::Ok);
  CHECK(!state().light);

  // Event log: newest first, with the source, and it wraps without losing the latest entries.
  boot(true, true);
  LogEntry ev[cfg::LOG_SIZE];
  CHECK(recent(ev, cfg::LOG_SIZE) == 2 && ev[1].event == Event::Boot);
  CHECK(ev[0].event == Event::DoorClosed && ev[0].source == Source::Sensor && ev[0].reason == Reason::Startup);
  CHECK(state().doorSource == Source::None);  // nobody moved it: read from the sensor at boot
  run(5000);
  press();
  CHECK(recent(ev, cfg::LOG_SIZE) == 4);  // a press that fires the relay is logged as the door event only
  CHECK(ev[0].event == Event::LightOn && ev[0].source == Source::Auto && ev[0].value == cfg::LIGHT_DEFAULT_S);
  CHECK(ev[1].event == Event::DoorOpening && ev[1].source == Source::Button && ev[1].reason == Reason::Command &&
        ev[1].t == 5);
  CHECK(ev[2].event == Event::DoorClosed && ev[2].reason == Reason::Startup);
  CHECK(ev[3].event == Event::Boot && ev[3].t == 0);
  CHECK(recent(ev, 2) == 2 && ev[0].event == Event::LightOn);
  note(Event::WifiUp);
  CHECK(recent(ev, 1) == 1 && ev[0].event == Event::WifiUp);
  for (size_t i = 0; i < cfg::LOG_SIZE; ++i) { lightOn(0); lightOff(); }
  CHECK(recent(ev, cfg::LOG_SIZE) == cfg::LOG_SIZE);
  CHECK(ev[0].event == Event::LightOff && ev[0].source == Source::Api);
  CHECK(ev[cfg::LOG_SIZE - 1].event == Event::LightOn);

  // Every door event carries the reason that caused it.
  boot(false, false);
  CHECK(lastIs(Event::DoorOpen, Source::Sensor, Reason::Startup));
  sensor(true);
  run(200);
  CHECK(lastIs(Event::DoorClosed, Source::Sensor, Reason::SensorClosed));  // detected, not commanded
  boot(true, false);
  press();
  CHECK(lastIs(Event::DoorOpening, Source::Button, Reason::Command));
  button(true); run(100); button(false); run(100);  // second press, too soon
  CHECK(lastIs(Event::ButtonIgnored, Source::Button, Reason::TooSoon));
  run(cfg::DOOR_TRAVEL_MS);
  CHECK(lastIs(Event::DoorClosed, Source::Button, Reason::NoMovement));
  press();
  sensor(false);
  run(cfg::DOOR_TRAVEL_MS);
  CHECK(lastIs(Event::DoorOpen, Source::Button, Reason::TravelEnd));
  CHECK(doorClose() == Cmd::Ok);
  CHECK(lastIs(Event::DoorClosing, Source::Api, Reason::Command));
  run(3000);
  CHECK(doorStop() == Cmd::Ok);
  CHECK(lastIs(Event::DoorOpen, Source::Api, Reason::Stopped));
  run(2000);
  doorClose();
  run(5000);
  sensor(true);
  run(200);
  CHECK(lastIs(Event::DoorClosed, Source::Api, Reason::SensorClosed));
  sensor(false);
  run(200);
  CHECK(lastIs(Event::DoorOpening, Source::Sensor, Reason::SensorReleased));
  run(cfg::DOOR_SETTLE_MS);
  sensor(true);
  run(200);
  CHECK(lastIs(Event::DoorClosed, Source::Sensor, Reason::CameBack));
  sensor(false);
  run(cfg::DOOR_TRAVEL_MS + 500);
  sensor(true);
  run(200);
  CHECK(lastIs(Event::DoorClosed, Source::Sensor, Reason::SensorClosed));
  sensor(false);
  run(cfg::DOOR_TRAVEL_MS + 500);
  doorClose();
  run(cfg::DOOR_CLOSE_TIMEOUT_MS + 100);
  CHECK(recent(ev, 2) == 2 && ev[0].event == Event::CloseFailed && ev[0].value == cfg::DOOR_CLOSE_TIMEOUT_MS / 1000 &&
        ev[1].event == Event::DoorClosing);  // close_failed replaces door_open
  CHECK(lightOn(0) == Cmd::Ok);
  CHECK(recent(ev, 1) == 1 && ev[0].event == Event::LightOn && ev[0].source == Source::Api && ev[0].value == 0);

  // The closed sensor bouncing when the door starts to move (real door, 2026-11-19) is not a "came back".
  boot(true, true);
  press();
  sensor(false); run(300); sensor(true); run(300); sensor(false);  // bounce, then really open
  run(cfg::DOOR_TRAVEL_MS);
  CHECK(lastIs(Event::DoorOpen, Source::Button, Reason::TravelEnd));
  CHECK(recent(ev, 3) == 3 && ev[1].event == Event::LightOn && ev[2].event == Event::DoorOpening);  // one light_on
  // A bounce that ends closed (door did not move): closed when the travel time ends, not "came back".
  boot(true, false);
  press();
  sensor(false); run(300); sensor(true);
  run(cfg::DOOR_TRAVEL_MS);
  CHECK(lastIs(Event::DoorClosed, Source::Button, Reason::NoMovement));

  // The opener reverses after a stop (real door, 2026-11-19): stopped while opening -> next pulse closes,
  // stopped while closing -> next pulse opens.
  boot(false, false);  // fully open
  CHECK(doorClose() == Cmd::Ok);
  run(5000);
  CHECK(doorStop() == Cmd::Ok && state().door == Door::Open);
  run(2000);
  CHECK(doorToggle() == Cmd::Ok);
  CHECK(lastIs(Event::DoorOpening, Source::Api, Reason::Command));  // not "closing"
  run(cfg::DOOR_TRAVEL_MS + 500);
  CHECK(lastIs(Event::DoorOpen, Source::Api, Reason::TravelEnd) && !state().closeFailed);
  CHECK(doorOpen() == Cmd::Noop);  // fully open
  CHECK(doorToggle() == Cmd::Ok && state().door == Door::Closing);  // after a full opening it closes
  run(5000);
  doorStop();
  run(2000);
  press();  // the push button follows the same rule
  CHECK(lastIs(Event::DoorOpening, Source::Button, Reason::Command));
  run(cfg::DOOR_TRAVEL_MS + 500);
  // Open while stopped part way down: one pulse, the opener goes up (was a no-op before 2.0.5).
  doorClose();
  run(5000);
  doorStop();
  CHECK(state().stopped == Dir::Down);
  run(2000);
  CHECK(doorOpen() == Cmd::Ok && state().door == Door::Opening && state().stopped == Dir::None);
  run(3000);
  CHECK(state().door == Door::Opening);  // a single pulse: nothing else sent
  run(cfg::DOOR_TRAVEL_MS);
  CHECK(lastIs(Event::DoorOpen, Source::Api, Reason::TravelEnd));
  CHECK(doorOpen() == Cmd::Noop);  // fully open again
  // Close while stopped part way down: three pulses (opens, stops, closes), then the sensor confirms.
  doorClose();
  run(5000);
  doorStop();
  run(2000);
  CHECK(doorClose() == Cmd::Ok && state().door == Door::Opening);
  CHECK(doorOpen() == Cmd::Busy);  // sequence in progress
  run(1300);
  CHECK(state().door == Door::Open);
  run(1300);
  CHECK(state().door == Door::Closing);
  CHECK(recent(ev, 3) == 3 && ev[0].event == Event::DoorClosing && ev[1].event == Event::DoorOpen &&
        ev[1].reason == Reason::Stopped && ev[2].event == Event::DoorOpening);
  run(3000);
  CHECK(state().door == Door::Closing);  // no further pulses
  sensor(true);
  run(200);
  CHECK(lastIs(Event::DoorClosed, Source::Api, Reason::SensorClosed));
  // Open while stopped part way up: closes, stops, opens.
  CHECK(doorOpen() == Cmd::Ok);
  sensor(false);
  run(5000);
  doorStop();
  run(2000);
  CHECK(state().stopped == Dir::Up);
  CHECK(doorOpen() == Cmd::Ok && state().door == Door::Closing);
  run(2600);
  CHECK(state().door == Door::Opening);
  run(cfg::DOOR_TRAVEL_MS + 500);
  CHECK(lastIs(Event::DoorOpen, Source::Api, Reason::TravelEnd));
  // A button press or a stop cancels the sequence.
  doorClose();
  run(5000);
  doorStop();
  run(2000);
  CHECK(doorClose() == Cmd::Ok);
  run(1300);  // second pulse sent: stopped
  CHECK(doorStop() == Cmd::Ok);  // cancels the third
  run(3000);
  CHECK(state().door == Door::Open);
  doorClose();  // stopped while opening now: one pulse closes
  CHECK(state().door == Door::Closing);
  run(3000);
  doorStop();
  run(2000);
  CHECK(doorClose() == Cmd::Ok);  // opens first
  run(300);
  press();  // cancels the sequence; too soon after the pulse, so the press itself is ignored
  CHECK(lastIs(Event::ButtonIgnored, Source::Button, Reason::TooSoon));
  run(3000);
  CHECK(state().door == Door::Opening);  // nothing else sent: the door keeps opening
  run(cfg::DOOR_TRAVEL_MS);
  CHECK(lastIs(Event::DoorOpen, Source::Api, Reason::TravelEnd));

  // Uptime keeps counting past 2^32 ticks (497 days): times and ages stay right.
  boot(true, false);
  run(10000);
  CHECK(doorOpen() == Cmd::Ok);
  testSkipTicks(0xFFFFFFFFull - 500);  // 5 s before the 32-bit limit, door still "opening"
  run(8000);                           // crosses it
  const uint32_t days497 = 42949672;   // 2^32 ticks in seconds
  CHECK(state().uptimeS == days497 + 13);
  CHECK(state().door == Door::Opening && state().doorSinceS == days497 + 3);
  CHECK(lightOn(30) == Cmd::Ok);
  CHECK(recent(ev, 1) == 1 && ev[0].event == Event::LightOn && ev[0].t == days497 + 13);
  run(30000);
  CHECK(!state().light);

  // Button noise shorter than the debounce time is ignored; a held button fires once.
  boot(true, false);
  button(true); run(20); button(false); run(200);
  CHECK(state().door == Door::Closed);
  button(true); run(cfg::DOOR_TRAVEL_MS + 500);
  CHECK(state().door == Door::Closed);  // sensor still closed when the travel time ended
  uint32_t r = state().rev;
  run(5000);
  CHECK(state().rev == r);

  // A button already held when the board boots does not trigger.
  boot(true, false);
  button(true);
  begin();
  run(2000);
  CHECK(state().door == Door::Closed && state().button);

  // Watchdog: refreshed while the main loop is alive, never once it stalls for WATCHDOG_LOOP_S.
  CHECK(watchdog::begin(false) == false);
  watchdog::tick();
  CHECK(watchdog::testRefreshes() == 0);  // no hardware watchdog without the timer
  CHECK(watchdog::begin(true));
  const uint32_t loopTicks = cfg::WATCHDOG_LOOP_S * 100;
  for (uint32_t i = 0; i < 3 * loopTicks; ++i) {
    if (i % 1000 == 0) watchdog::heartbeat();  // main loop alive, even with 10 s gaps (WiFi.begin)
    watchdog::tick();
  }
  CHECK(watchdog::testRefreshes() == 3 * loopTicks);
  const uint32_t before = watchdog::testRefreshes();
  watchdog::heartbeat();
  for (uint32_t i = 0; i < 2 * loopTicks; ++i) watchdog::tick();  // main loop stalls
  CHECK(watchdog::testRefreshes() - before == loopTicks);         // refreshes stop after 60 s
  watchdog::heartbeat();
  watchdog::tick();
  CHECK(watchdog::testRefreshes() - before == loopTicks + 1);     // (before the reset: resumes)

  // Door timings from the settings apply to the next movement.
  boot(true, false);
  configure({10, 15, cfg::LIGHT_DEFAULT_S, cfg::NIGHT_LEVEL_DEFAULT});
  doorOpen();
  sensor(false);
  run(9900);
  CHECK(state().door == Door::Opening);
  run(200);
  CHECK(state().door == Door::Open);
  run(2000);
  doorClose();
  run(14900);
  CHECK(state().door == Door::Closing);
  run(200);
  CHECK(state().closeFailed);
  CHECK(recent(ev, 1) == 1 && ev[0].event == Event::CloseFailed && ev[0].value == 15);
  configure({cfg::DOOR_TRAVEL_MS / 1000, cfg::DOOR_CLOSE_TIMEOUT_MS / 1000, cfg::LIGHT_DEFAULT_S, cfg::NIGHT_LEVEL_DEFAULT});

  // Night from the light level: must hold DEBOUNCE_NIGHT_MS, hysteresis, own lamp ignored.
  const Config def{cfg::DOOR_TRAVEL_MS / 1000, cfg::DOOR_CLOSE_TIMEOUT_MS / 1000, cfg::LIGHT_DEFAULT_S, 700};
  boot(true, false);
  configure(def);
  run(cfg::LAMP_SETTLE_MS);  // the lamp settle time also runs after boot
  CHECK(!state().night);
  testLightLevel(720);
  run(cfg::DEBOUNCE_NIGHT_MS - 1000);
  CHECK(!state().night);
  run(1500);
  CHECK(state().night && state().lightLevel == 720);
  testLightLevel(690);  // inside the hysteresis band: still night
  run(cfg::DEBOUNCE_NIGHT_MS + 10000);
  CHECK(state().night);
  testLightLevel(700 - cfg::NIGHT_HYSTERESIS - 1);
  run(cfg::DEBOUNCE_NIGHT_MS + 500);
  CHECK(!state().night);
  testLightLevel(900);  // dark for less than the debounce time (someone in front of the sensor)
  run(30000);
  testLightLevel(100);
  run(cfg::DEBOUNCE_NIGHT_MS + 10000);
  CHECK(!state().night);
  testLightLevel(900);
  run(cfg::DEBOUNCE_NIGHT_MS + 500);
  CHECK(state().night);
  lightOn(0);
  testLightLevel(300);  // the sensor sees our lamp
  run(5 * cfg::DEBOUNCE_NIGHT_MS);
  CHECK(state().night);
  lightOff();  // still bright after the lamp went off: real daylight, day once settled and held
  run(cfg::LAMP_SETTLE_MS + cfg::DEBOUNCE_NIGHT_MS - 1000);
  CHECK(state().night);
  run(2000);
  CHECK(!state().night);
  // At boot the stored night level decides at once, not a minute later.
  boot(true, false);
  testLightLevel(650);
  configure({20, 40, 120, 600});
  CHECK(state().night);
  // The light time from the settings: auto light, toggle and the API default.
  boot(true, true);
  configure({20, 40, 300, 700});
  CHECK(lightDefaultS() == 300);
  press();
  CHECK(recent(ev, 1) == 1 && ev[0].event == Event::LightOn && ev[0].source == Source::Auto && ev[0].value == 300);
  lightOff();
  lightToggle();
  CHECK(state().light && state().lightRemainingS == 300);
  configure(def);

  // Settings: defaults when the flash is blank, save/load, newest copy wins, a corrupted copy is skipped.
  memset(settings::testFlash(), 0xFF, 2048);
  settings::begin();
  CHECK(!settings::stored() && !settings::configured());
  CHECK(!strcmp(settings::get().name, "Garage") && settings::get().openS == cfg::DOOR_TRAVEL_MS / 1000);
  settings::Data d = settings::defaults();
  strcpy(d.ssid, "home");
  strcpy(d.password, "secret123");
  strcpy(d.token, "tok-12345");
  CHECK(settings::save(d));
  settings::begin();  // as after a reset
  CHECK(settings::stored() && settings::configured() && !strcmp(settings::get().password, "secret123"));
  d.openS = 25;
  CHECK(settings::save(d));  // goes to the other block
  settings::begin();
  CHECK(settings::get().openS == 25);
  settings::testFlash()[1024 + 20] ^= 0x55;  // corrupt the newest copy (second block)
  settings::begin();
  CHECK(settings::stored() && settings::get().openS == cfg::DOOR_TRAVEL_MS / 1000);  // previous copy
  settings::testFlash()[20] ^= 0x55;  // corrupt both
  settings::begin();
  CHECK(!settings::stored());

  // Settings written by 2.0.0-2.0.2 are kept after the update, new fields at their defaults.
  memset(settings::testFlash(), 0xFF, 2048);
  settings::begin();
  d = settings::defaults();
  strcpy(d.ssid, "home");
  strcpy(d.password, "secret123");
  strcpy(d.token, "tok-12345");
  strcpy(d.name, "IOT-Garaxe");
  d.openS = 25;
  d.closeS = 150;  // valid before 2.0.3 (up to 180): brought into the new range, settings kept
  CHECK(settings::testSaveV1(d));
  settings::begin();
  CHECK(settings::stored() && !strcmp(settings::get().ssid, "home") && !strcmp(settings::get().password, "secret123") &&
        !strcmp(settings::get().token, "tok-12345") && !strcmp(settings::get().name, "IOT-Garaxe"));
  CHECK(settings::get().openS == 25 && settings::get().closeS == settings::CLOSE_MAX_S && settings::get().lightS == cfg::LIGHT_DEFAULT_S &&
        settings::get().nightLevel == cfg::NIGHT_LEVEL_DEFAULT && settings::get().display == 1);
  d = settings::get();
  d.display = 0;
  d.nightLevel = 650;
  d.lightS = 300;
  CHECK(settings::save(d));  // new format, in the other block
  settings::begin();
  CHECK(settings::get().nightLevel == 650 && settings::get().lightS == 300 && settings::get().display == 0 &&
        !strcmp(settings::get().ssid, "home"));
  settings::testFlash()[1024 + 20] ^= 0x55;  // new copy corrupted: the old one is still there
  settings::begin();
  CHECK(settings::stored() && settings::get().nightLevel == cfg::NIGHT_LEVEL_DEFAULT && settings::get().openS == 25);

  // Settings validation.
  d = settings::defaults();
  CHECK(settings::validate(d) == nullptr);
  d.openS = 4;
  CHECK(settings::validate(d) && !strcmp(settings::validate(d), "invalid_open_time"));
  d = settings::defaults();
  d.closeS = 101;
  CHECK(settings::validate(d) && !strcmp(settings::validate(d), "invalid_close_time"));
  d = settings::defaults();
  d.lightS = 9;
  CHECK(settings::validate(d) && !strcmp(settings::validate(d), "invalid_light_time"));
  d.lightS = 601;
  CHECK(settings::validate(d) && !strcmp(settings::validate(d), "invalid_light_time"));
  d = settings::defaults();
  d.nightLevel = 0;
  CHECK(settings::validate(d) && !strcmp(settings::validate(d), "invalid_night_level"));
  d.nightLevel = 1024;
  CHECK(settings::validate(d) && !strcmp(settings::validate(d), "invalid_night_level"));
  d = settings::defaults();
  CHECK(d.display == 1);
  d.display = 2;
  CHECK(settings::validate(d) && !strcmp(settings::validate(d), "invalid_display"));
  d = settings::defaults();
  strcpy(d.token, "short");
  CHECK(settings::validate(d) && !strcmp(settings::validate(d), "invalid_token"));
  strcpy(d.token, "has space1");
  CHECK(settings::validate(d) && !strcmp(settings::validate(d), "invalid_token"));
  d = settings::defaults();
  strcpy(d.ssid, "x");
  strcpy(d.password, "1234567");
  CHECK(settings::validate(d) && !strcmp(settings::validate(d), "invalid_password"));
  d.name[0] = 0;
  CHECK(settings::validate(d) != nullptr);
  CHECK(!settings::save(d));

  // Settings written by 2.0.3-2.0.7 (GAR2) are kept after the update, the hub URL empty; the next save
  // writes the current format.
  memset(settings::testFlash(), 0xFF, 2048);
  settings::begin();
  d = settings::defaults();
  strcpy(d.ssid, "home");
  strcpy(d.password, "secret123");
  strcpy(d.token, "tok-12345");
  strcpy(d.name, "IOT-Garaxe");
  d.openS = 25;
  d.closeS = 40;
  d.lightS = 300;
  d.nightLevel = 650;
  d.display = 0;
  CHECK(settings::testSaveV2(d));
  settings::begin();
  {
    const settings::Data& g = settings::get();
    CHECK(settings::stored() && !strcmp(g.ssid, "home") && !strcmp(g.password, "secret123") && !strcmp(g.token, "tok-12345") &&
          !strcmp(g.name, "IOT-Garaxe") && g.openS == 25 && g.closeS == 40 && g.lightS == 300 && g.nightLevel == 650 &&
          g.display == 0 && g.hubUrl[0] == 0);
  }
  d = settings::get();
  strcpy(d.hubUrl, "http://10.1.1.20:8000/api/devices/push/0123456789abcdef");
  CHECK(settings::save(d));  // GAR3, in the other block
  CHECK(!memcmp(settings::testFlash() + 1024, "3RAG", 4));  // "GAR3", little-endian
  settings::begin();
  CHECK(!strcmp(settings::get().hubUrl, "http://10.1.1.20:8000/api/devices/push/0123456789abcdef") &&
        settings::get().nightLevel == 650 && !strcmp(settings::get().ssid, "home"));
  settings::testFlash()[1024 + 20] ^= 0x55;  // new copy corrupted: the GAR2 one is still read
  settings::begin();
  CHECK(settings::stored() && settings::get().hubUrl[0] == 0 && settings::get().nightLevel == 650);
  // A GAR1 copy also comes through with the hub URL empty.
  memset(settings::testFlash(), 0xFF, 2048);
  settings::begin();
  CHECK(settings::testSaveV1(d));
  settings::begin();
  CHECK(settings::stored() && !strcmp(settings::get().name, "IOT-Garaxe") && settings::get().hubUrl[0] == 0);

  // Hub URL: empty, or http:// + IPv4 [+ :port] + /path; anything else is refused.
  CHECK(settings::validHubUrl(""));
  CHECK(settings::validHubUrl("http://10.1.1.20:8000/api/devices/push/0123456789abcdef"));
  CHECK(settings::validHubUrl("http://192.168.1.2/"));
  CHECK(settings::validHubUrl("http://0.0.0.0:65535/p"));
  const char* badUrls[] = {
      "http://hub.lan:8000/push",        // hostname
      "https://10.1.1.20/push",          // TLS
      "http://10.1.1.20:0/push",         // port 0
      "http://10.1.1.20:70000/push",     // port too big
      "http://10.1.1.256/push",          // octet 256
      "http://10.1.1/push",              // three octets
      "http://10.1.1.20.5/push",         // five
      "http://10.1.1.20",                // no path
      "http://10.1.1.20:/push",          // empty port
      "http://10.1.1.20/pu sh",          // space
      "http://10.1.1.20/push\r",         // CR
      "http://10.1.1.20/push\n",         // LF
      "10.1.1.20/push",                  // no scheme
  };
  for (const char* u : badUrls) CHECK(!settings::validHubUrl(u));
  char longUrl[97];
  memset(longUrl, 'a', sizeof longUrl - 1);
  memcpy(longUrl, "http://10.1.1.20/", 17);
  longUrl[96] = 0;  // 96 characters
  CHECK(!settings::validHubUrl(longUrl));
  longUrl[95] = 0;  // 95 characters
  CHECK(settings::validHubUrl(longUrl));
  d = settings::defaults();
  strcpy(d.hubUrl, "https://10.1.1.20/push");
  CHECK(settings::validate(d) && !strcmp(settings::validate(d), "invalid_hub_url"));
  CHECK(!settings::save(d));

  // A settings POST that only changes the hub URL is a change to save.
  {
    settings::Data a = settings::defaults(), c = settings::defaults();
    CHECK(!api::settingsDiff(a, c));
    strcpy(c.hubUrl, "http://10.1.1.20/push");
    CHECK(api::settingsDiff(a, c));
    c = a;
    c.name[10] = 'x';  // after the string's end: not a change
    CHECK(!api::settingsDiff(a, c));
  }

  // /state and /info: valid JSON with the network name (escaped) and the push status; neither moves rev.
  {
    char js[1024];
    boot(true, false);
    const garage::State st = state();
    const api::Network wifi{"10.1.3.114", -60, "Casa \"A\"\\1"};
    size_t len = api::stateJson(js, sizeof js, st, true, wifi, api::Push{"off", 0});
    CHECK(len < sizeof js && jsonValid(js));
    CHECK(strstr(js, "\"wifi\":{\"ip\":\"10.1.3.114\",\"rssi\":-60,\"ssid\":\"Casa \\\"A\\\"\\\\1\"}"));
    CHECK(strstr(js, "\"push\":{\"state\":\"off\",\"fails\":0}}"));
    char rev[32];
    snprintf(rev, sizeof rev, "{\"rev\":%lu,", (unsigned long)st.rev);
    CHECK(!strncmp(js, rev, strlen(rev)));
    const api::Network weaker{"10.1.3.114", -85, "Casa \"A\"\\1"};
    len = api::stateJson(js, sizeof js, state(), true, weaker, api::Push{"failing", 4294967295u});
    CHECK(len < sizeof js && jsonValid(js) && !strncmp(js, rev, strlen(rev)) && state().rev == st.rev);
    CHECK(strstr(js, "\"push\":{\"state\":\"failing\",\"fails\":4294967295}"));
    const api::Network offline{"0.0.0.0", 0, ""};
    len = api::stateJson(js, sizeof js, state(), false, offline, api::Push{"off", 0});
    CHECK(len < sizeof js && jsonValid(js) && strstr(js, "\"ssid\":\"\"}"));

    const api::Info info{"garage-33ad84", "Garaxe \"1\"", "normal", "0.6.0", "pin", "B4:3A:45:33:AD:84", true};
    len = api::infoJson(js, sizeof js, info);
    CHECK(len < sizeof js && jsonValid(js));
    CHECK(strstr(js, "\"name\":\"Garaxe \\\"1\\\"\"") && strstr(js, "\"auth\":true,\"push\":true,"));
    CHECK(strstr(js, "\"sw_version\":\"" FW_VERSION "\""));
  }

  // Dates: null until the board has the time, then in every place.
  {
    char js[1024];
    boot(true, false);
    lightOn(120);
    run(2000);
    const api::Network wifi{"10.1.3.114", -60, "home"};
    api::stateJson(js, sizeof js, state(), true, wifi, api::Push{"off", 0});
    CHECK(jsonValid(js) && strstr(js, "\"boot_id\":\"00000000\",\"uptime_s\":2,\"time\":null,\"booted_at\":null,"));
    CHECK(strstr(js, "\"changed_at\":null,") && strstr(js, "\"remaining_s\":118,\"off_at\":null}"));
    offerTime(1798045200000);  // 2026-12-23T17:00:00Z
    api::stateJson(js, sizeof js, state(), true, wifi, api::Push{"off", 0});
    CHECK(jsonValid(js) && strstr(js, "\"time\":\"2026-12-23T17:00:00Z\",\"booted_at\":\"2026-12-23T16:59:58Z\","));
    CHECK(strstr(js, "\"changed_at\":\"2026-12-23T16:59:58Z\",") && strstr(js, "\"off_at\":\"2026-12-23T17:01:58Z\"}"));
    lightOn(0);  // no limit: on, and no date to switch off
    api::stateJson(js, sizeof js, state(), true, wifi, api::Push{"off", 0});
    CHECK(strstr(js, "\"state\":\"on\",\"timed\":false,\"remaining_s\":0,\"off_at\":null}"));

    LogEntry e{};
    CHECK(entry(lastSeq(), e));
    api::logEntryJson(js, sizeof js, lastSeq(), e);
    CHECK(!strcmp(js, "{\"seq\":5,\"t\":2,\"at\":\"2026-12-23T17:00:00Z\",\"event\":\"light_on\",\"source\":\"api\",\"reason\":\"none\",\"value\":0}"));
    size_t len = api::logHeadJson(js, sizeof js, state());  // the answer as http.cpp puts it together
    for (uint32_t seq = lastSeq(); entry(seq, e); --seq) {
      if (seq != lastSeq()) js[len++] = ',';
      len += api::logEntryJson(js + len, sizeof js - len, seq, e);
    }
    strcpy(js + len, "]}");
    const char* start = "{\"boot_id\":\"00000000\",\"uptime_s\":2,\"time\":\"2026-12-23T17:00:00Z\",\"events\":[{\"seq\":5,";
    CHECK(jsonValid(js) && !strncmp(js, start, strlen(start)));
  }

  // The widest answers fit where they are written: a push that does not fit would be dropped.
  {
    constexpr uint32_t MAX = 4294967295u;
    char js[1024], quotes[sizeof settings::Data::ssid];
    memset(quotes, '"', sizeof quotes - 1);
    quotes[sizeof quotes - 1] = 0;
    State w{};
    w.rev = w.uptimeS = w.doorSinceS = w.lightRemainingS = MAX;
    w.now = w.bootedAt = w.doorChangedAt = 4102444799u;
    w.door = Door::Opening;
    w.doorSource = Source::Button;
    w.stopped = Dir::Down;
    w.light = w.lightTimed = true;
    w.lightLevel = 65535;
    size_t len = api::stateJson(js, sizeof js, w, false, {"255.255.255.255", -2147483647, quotes}, {"failing", MAX});
    CHECK(len < sizeof js && jsonValid(js));
    CHECK(strlen("{\"device_id\":\"garage-ddeeff\",\"state\":") + len + 2 <= push::BODY_MAX);
    printf("widest state: %zu bytes\n", len);

    size_t widest = 0;
    for (int ev = 0; ev <= (int)Event::ClockSet; ++ev)
      for (int why = 0; why <= (int)Reason::Startup; ++why) {
        const LogEntry e{MAX, (Event)ev, Source::Button, (Reason)why, MAX, 4102444799u};
        len = api::logEntryJson(js, sizeof js, MAX, e);
        CHECK(jsonValid(js));
        if (len > widest) widest = len;
      }
    CHECK(widest + 1 < api::LOG_PART);  // and its comma
    CHECK(api::logHeadJson(js, sizeof js, w) < api::LOG_PART);
    CHECK(api::stateJson(js, 100, w, false, {"", 0, quotes}, {"off", 0}) >= 100 && strlen(js) == 99);  // cut, never past the end

    // Every answer written at once fits http.cpp's buffer, with what goes around it.
    len = api::stateJson(js, sizeof js, w, false, {"255.255.255.255", -2147483647, quotes}, {"failing", MAX});
    CHECK(strlen("{\"result\":\"testing_wifi\",\"state\":}") + len < api::ANSWER_MAX);
    static char all[4096];
    settings::Data d{};
    memset(d.name, '"', sizeof d.name - 1);
    memset(d.ssid, '"', sizeof d.ssid - 1);
    memset(d.password, '"', sizeof d.password - 1);
    memset(d.token, '"', sizeof d.token - 1);
    memset(d.hubUrl, '"', sizeof d.hubUrl - 1);
    d.openS = d.closeS = d.lightS = d.nightLevel = 65535;
    len = api::settingsJson(all, sizeof all, d, true, false, false);
    CHECK(jsonValid(all) && strstr(all, "\"token\":") && !strstr(all, "\"password\""));
    CHECK(strlen("{\"result\":\"testing_wifi\",\"settings\":}") + len < api::ANSWER_MAX);
    printf("widest settings: %zu bytes\n", len);
    len = api::settingsJson(all, sizeof all, d, false, true, true);
    CHECK(jsonValid(all) && !strstr(all, "\"token\":") && strstr(all, "\"token_set\":true"));
    settings::Data one = settings::defaults();
    strcpy(one.name, "Ga\"rage");
    strcpy(one.ssid, "home");
    strcpy(one.token, "12345678");
    strcpy(one.hubUrl, "http://10.1.1.20:8000/x");
    api::settingsJson(all, sizeof all, one, false, true, false);
    CHECK(!strcmp(all, "{\"name\":\"Ga\\\"rage\",\"wifi_ssid\":\"home\",\"wifi_password_set\":false,\"token_set\":true,"
                       "\"open_s\":20,\"close_s\":40,\"light_s\":120,\"night_level\":700,\"display\":true,"
                       "\"hub_url\":\"http://10.1.1.20:8000/x\",\"stored\":true,\"wifi_trying\":false}"));
    strcpy(one.password, "a password");
    api::settingsJson(all, sizeof all, one, true, false, true);
    CHECK(strstr(all, "\"wifi_password_set\":true,\"token_set\":true,\"token\":\"12345678\",\"open_s\":20,"));
    CHECK(strstr(all, "\"stored\":false,\"wifi_trying\":true}") && !strstr(all, "a password"));
    len = api::infoJson(all, sizeof all, {"garage-ddeeff", d.name, "unconfigured", "255.255.255-rc255", "independent_watchdog", "DE:AD:BE:EF:DE:AD", false});
    CHECK(jsonValid(all) && len < api::ANSWER_MAX);
    printf("widest info: %zu bytes\n", len);
  }

  // JSON field readers.
  char out[16];
  uint32_t n = 0;
  const char* body = "{\"name\" : \"Ga\\\"r\\u0041ge\", \"open_s\":30, \"token\":\"abc\", \"x\":\"name\"}";
  CHECK(json::str(body, "name", out, sizeof out) == json::Ok && !strcmp(out, "Ga\"rAge"));
  CHECK(json::num(body, "open_s", n) == json::Ok && n == 30);
  CHECK(json::str(body, "missing", out, sizeof out) == json::Missing);
  CHECK(json::str(body, "open_s", out, sizeof out) == json::Invalid);  // not a string
  CHECK(json::num(body, "token", n) == json::Invalid);
  CHECK(json::str("{\"a\":\"0123456789abcdefXYZ\"}", "a", out, sizeof out) == json::Invalid);  // too long
  CHECK(json::str("{\"a\":\"\\u00e9\"}", "a", out, sizeof out) == json::Invalid);  // escaped non-ASCII
  CHECK(json::str("{\"a\":\"caf\xc3\xa9\"}", "a", out, sizeof out) == json::Ok && !strcmp(out, "caf\xc3\xa9"));
  CHECK(json::str("{\"a\":\"unterminated}", "a", out, sizeof out) == json::Invalid);
  CHECK(json::num("{\"a\":1.5}", "a", n) == json::Invalid);
  bool f = true;
  CHECK(json::flag("{\"display\": false}", "display", f) == json::Ok && !f);
  CHECK(json::flag("{\"display\":true}", "display", f) == json::Ok && f);
  CHECK(json::flag("{\"display\":1}", "display", f) == json::Invalid);
  CHECK(json::flag("{}", "display", f) == json::Missing);

  printf(failures ? "%d FAILED\n" : "all tests passed\n", failures);
  return failures ? EXIT_FAILURE : EXIT_SUCCESS;
}

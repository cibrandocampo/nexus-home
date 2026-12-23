// Host test for the board's date: the clock itself, the dates the garage core stamps with it, and the boot id.
#include "../firmware/config.h"
#include "../firmware/clock.h"
#include "../firmware/garage.h"
#include "../firmware/settings.h"
#include "../firmware/bootid.h"
#include <SoftwareATSE.h>
#include <string>

int pins[32];
uint32_t fakeMillis;

using namespace garage;
static int failures = 0;

#define CHECK(cond) \
  do { if (!(cond)) { printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond); ++failures; } } while (0)

static void section(const char* name) { printf("  clock: %s\n", name); }

static bool parses(const char* s, int64_t want) {
  int64_t ms = -1;
  return clk::parse(s, strlen(s), ms) && ms == want;
}
static bool refused(const char* s) {
  int64_t ms;
  return !clk::parse(s, strlen(s), ms);
}
static std::string text(uint32_t s) {
  char out[clk::TEXT];
  clk::format(out, s);
  return out;
}

constexpr int64_t T0 = 1798045200000;  // 2026-12-23T17:00:00Z
constexpr uint32_t S0 = 1798045200;
constexpr uint32_t HOUR = 3600 * 100;  // in ticks

static void testText() {
  section("text to time");
  CHECK(parses("2026-12-23T17:00:00.123Z", T0 + 123));
  CHECK(parses("2024-01-01T00:00:00.000Z", 1704067200000));
  CHECK(parses("2024-02-29T12:00:00.000Z", 1709208000000));
  CHECK(parses("2099-12-31T23:59:59.999Z", 4102444799999));
  for (const char* bad : {"", "2026-12-23T17:00:00Z", "2026-12-23T17:00:00.123", "2026-12-23T17:00:00.1234Z",
                          "2026-12-23 17:00:00.123Z", "2026/12/23T17:00:00.123Z", "2026-12-23T17:00:00.12aZ",
                          "2026-04-31T00:00:00.000Z", "2026-02-29T00:00:00.000Z", "2026-13-01T00:00:00.000Z",
                          "2026-00-01T00:00:00.000Z", "2026-01-00T00:00:00.000Z", "2026-01-01T24:00:00.000Z",
                          "2026-01-01T00:60:00.000Z", "2026-01-01T00:00:60.000Z", "2023-12-31T23:59:59.999Z",
                          "2100-01-01T00:00:00.000Z", "-026-12-23T17:00:00.123Z"})
    CHECK(refused(bad));

  section("time to text");
  CHECK(text(1709208000) == "2024-02-29T12:00:00Z");
  CHECK(text(2085978496) == "2036-02-07T06:28:16Z");  // NTP's 32-bit seconds wrap
  CHECK(text(2147483648u) == "2038-01-19T03:14:08Z");  // a signed 32-bit time wraps
  CHECK(text(4102444799u) == "2099-12-31T23:59:59Z");
  for (uint32_t day = 19723; day < 47482; ++day) {  // every day of 2024-2099, both ways
    int64_t ms;
    std::string s = text(day * 86400u + 45296);
    s.replace(19, 1, ".000Z");
    if (!clk::parse(s.c_str(), s.size(), ms) || ms != (int64_t)(day * 86400ll + 45296) * 1000) {
      CHECK(!"a day does not survive the round trip");
      break;
    }
  }
}

static void testOffer() {
  using clk::Result;
  section("no date before the first time");
  clk::reset();
  CHECK(clk::at(0) == 0 && clk::at(123456) == 0);
  CHECK(clk::offer(T0, 1000).result == Result::First);
  CHECK(clk::at(1000) == S0 && clk::at(1100) == S0 + 1 && clk::at(0) == S0 - 10);

  section("within 2 s: left alone");
  CHECK(clk::offer(T0 + 2000, 1000).result == Result::Ignored);
  CHECK(clk::offer(T0 - 2000, 1000).result == Result::Ignored);
  CHECK(clk::at(1000) == S0);

  section("ahead: taken at once");
  const clk::Offer ahead = clk::offer(T0 + 2001, 1000);
  CHECK(ahead.result == Result::Corrected && ahead.byS == 2);
  CHECK(clk::at(1000) == S0 + 2);

  section("behind: only when two agree");
  clk::reset();
  clk::offer(T0, 0);
  CHECK(clk::offer(T0 - 60000, 0).result == Result::Ignored && clk::at(0) == S0);
  const clk::Offer back = clk::offer(T0 - 60000 + 1500 + 5000, 500);  // 5 s later, 1.5 s less late
  CHECK(back.result == Result::Corrected && back.byS == 58);
  CHECK(clk::at(0) == S0 - 59);  // the later of the two (58.5 s), not the first

  section("one late time between good ones changes nothing");
  clk::reset();
  clk::offer(T0, 0);
  CHECK(clk::offer(T0 - 6700, 0).result == Result::Ignored);
  CHECK(clk::offer(T0, 0).result == Result::Ignored);
  CHECK(clk::offer(T0 - 6700, 0).result == Result::Ignored);  // the first one was forgotten
  CHECK(clk::at(0) == S0);

  section("two late times that do not agree");
  clk::reset();
  clk::offer(T0, 0);
  CHECK(clk::offer(T0 - 5000, 0).result == Result::Ignored);
  CHECK(clk::offer(T0 - 60000, 0).result == Result::Ignored);
  CHECK(clk::at(0) == S0);
  CHECK(clk::offer(T0 - 60000, 0).result == Result::Corrected);

  section("a correction ahead forgets the pending step back");
  clk::reset();
  clk::offer(T0, 0);
  clk::offer(T0 - 60000, 0);
  CHECK(clk::offer(T0 + 60000, 0).result == Result::Corrected);
  CHECK(clk::offer(T0 - 60000, 0).result == Result::Ignored);

  section("a year of ticks");
  clk::reset();
  clk::offer(T0, 0);
  CHECK(clk::at(365ull * 24 * HOUR) == S0 + 365u * 86400);
}

static void run(uint32_t ms) { for (uint32_t i = 0; i < ms / 10; ++i) tick(); }
static void boot() {
  memset(pins, 0, sizeof pins);
  pins[cfg::PIN_BUTTON] = HIGH;
  pins[cfg::PIN_DOOR_SENSOR] = LOW;  // closed
  begin();
}
static LogEntry newest() {
  LogEntry e{};
  CHECK(entry(lastSeq(), e));
  return e;
}

static void testStamps() {
  LogEntry e{};
  section("events from before the first time are dated when it comes");
  boot();
  CHECK(lastSeq() == 2);  // boot, door_closed
  run(5000);
  lightOn(0);
  CHECK(newest().at == 0 && state().doorChangedAt == 0 && state().bootedAt == 0);
  run(10000);
  const uint32_t rev = state().rev;
  offerTime(T0);  // 15 s after the boot
  CHECK(state().bootedAt == S0 - 15 && state().doorChangedAt == S0 - 15);
  CHECK(entry(1, e) && e.event == Event::Boot && e.at == S0 - 15);
  CHECK(entry(3, e) && e.event == Event::LightOn && e.at == S0 - 10);
  CHECK(lastSeq() == 4 && newest().event == Event::ClockSet && newest().value == 0 && newest().at == S0);
  CHECK(newest().source == Source::Api);
  CHECK(!strcmp(name(newest().event), "clock_set"));
  CHECK(state().rev == rev);  // not a change of state

  section("events after it are dated as they happen");
  run(20000);
  lightOff();
  CHECK(newest().at == S0 + 20);
  CHECK(doorOpen() == Cmd::Ok);
  CHECK(state().doorChangedAt == S0 + 20);

  section("a correction keeps the dates already given");
  const uint32_t opened = lastSeq();
  offerTime(T0 + 20000 + 9999);  // 9 s: corrected, not logged
  CHECK(lastSeq() == opened);
  CHECK(entry(opened, e) && e.at == S0 + 20 && state().doorChangedAt == S0 + 20 && state().bootedAt == S0 - 15);
  run(1000);
  lightOn(0);
  CHECK(newest().at == S0 + 30);

  section("corrections of 10 s or more are logged, once an hour");
  boot();
  offerTime(T0);
  const uint32_t first = lastSeq();
  const uint32_t before = state().rev;
  offerTime(T0 + 10000);
  CHECK(lastSeq() == first + 1 && newest().event == Event::ClockSet && newest().value == 10);
  offerTime(T0 + 40000);
  CHECK(lastSeq() == first + 1);
  testSkipTicks(HOUR - 1);
  offerTime(T0 + 80000 + 3600000);
  CHECK(lastSeq() == first + 1);
  testSkipTicks(1);
  offerTime(T0 + 120000 + 3600000);
  CHECK(lastSeq() == first + 2 && newest().value == 39);  // 80 s to 120 s, one tick later
  CHECK(state().rev == before);

  section("a restart forgets the date");
  boot();
  CHECK(state().bootedAt == 0 && newest().at == 0 && lastSeq() == 2);
}

static void testSeq() {
  section("numbers across a full log");
  boot();
  LogEntry e{};
  CHECK(!entry(0, e) && !entry(3, e));
  for (int i = 0; i < 200; ++i) note(i % 2 ? Event::WifiUp : Event::WifiDown);  // entries 3 to 202
  CHECK(lastSeq() == 202);
  CHECK(!entry(203, e) && !entry(202 - cfg::LOG_SIZE, e));
  LogEntry all[cfg::LOG_SIZE];
  CHECK(recent(all, cfg::LOG_SIZE) == cfg::LOG_SIZE);
  for (uint32_t i = 0; i < cfg::LOG_SIZE; ++i)
    CHECK(entry(202 - i, e) && e.event == all[i].event && e.event == (i % 2 ? Event::WifiDown : Event::WifiUp));
}

static void testBootId() {
  uint8_t* flash = settings::testFlash();
  const uint32_t block = settings::FLASH_BLOCK, end = settings::FLASH_END;
  memset(flash, 0xFF, end + block);
  settings::begin();
  settings::Data d = settings::defaults();
  strcpy(d.ssid, "home");
  strcpy(d.token, "a-token-to-keep");
  CHECK(settings::save(d) && settings::save(d));  // both blocks in use
  const std::string saved((char*)flash, end);

  section("boot id from the random generator");
  CHECK(!strcmp(bootid::get(), "00000000"));
  SATSE = FakeATSE{};
  bootid::begin();
  CHECK(!strcmp(bootid::get(), "1a2b3c4d") && SATSE.calls == 1);
  SATSE.next = 0xff;
  bootid::begin();
  CHECK(!strcmp(bootid::get(), "000000ff"));

  section("boot id after failed attempts");
  SATSE = FakeATSE{};
  SATSE.failures = 2;
  bootid::begin();
  CHECK(!strcmp(bootid::get(), "1a2b3c4d") && SATSE.calls == 3);
  for (uint32_t i = 0; i < block; ++i)
    if (flash[end + i] != 0xFF) { CHECK(!"the counter was written without need"); break; }

  section("boot id from the counter: never the same twice");
  SATSE.failures = 100;
  bootid::begin();
  const std::string one = bootid::get();
  bootid::begin();
  const std::string two = bootid::get();
  CHECK(one == "00000001" && two == "00000002");
  flash[end + 4] ^= 1;  // a damaged counter starts again instead of giving a wild value
  bootid::begin();
  CHECK(!strcmp(bootid::get(), "00000001"));

  section("the settings are intact");
  CHECK(saved == std::string((char*)flash, end));
  settings::begin();
  CHECK(settings::stored() && !strcmp(settings::get().token, "a-token-to-keep"));
}

int main() {
  testText();
  testOffer();
  testStamps();
  testSeq();
  testBootId();
  printf(failures ? "clock: %d FAILED\n" : "clock: all tests passed\n", failures);
  return failures ? EXIT_FAILURE : EXIT_SUCCESS;
}

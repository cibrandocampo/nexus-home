#include "clock.h"

namespace clk {
namespace {

constexpr int64_t MS_PER_TICK = 10;  // the garage core's 100 Hz
constexpr int64_t SLACK_MS = 2000;   // off by less: a request's latency, not worth a correction
constexpr int     YEAR_MIN = 2024, YEAR_MAX = 2099;

bool    known = false;
int64_t offset = 0;         // milliseconds since 1970 at tick 0
bool    stepBack = false;   // the last time offered was behind the board...
int64_t stepBackTo = 0;     // ...and implies this offset

// Days since 1970-01-01 and back (Howard Hinnant's civil calendar algorithms).
int32_t daysFromCivil(int y, int m, int d) {
  y -= m <= 2;
  const int era = y / 400;
  const int yoe = y - era * 400;
  const int doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
  return era * 146097 + yoe * 365 + yoe / 4 - yoe / 100 + doy - 719468;
}

void civilFromDays(int32_t z, int& y, int& m, int& d) {
  z += 719468;
  const int era = z / 146097;
  const int doe = z - era * 146097;
  const int yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
  const int doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
  const int mp = (5 * doy + 2) / 153;
  d = doy - (153 * mp + 2) / 5 + 1;
  m = mp + (mp < 10 ? 3 : -9);
  y = yoe + era * 400 + (m <= 2);
}

int daysIn(int y, int m) {
  static const uint8_t DAYS[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
  return m == 2 && y % 4 == 0 && (y % 100 != 0 || y % 400 == 0) ? 29 : DAYS[m - 1];
}

int digits(const char* s, int n) {
  int v = 0;
  while (n--) v = v * 10 + (*s++ - '0');
  return v;
}

int64_t distance(int64_t a, int64_t b) { return a > b ? a - b : b - a; }

Offer correct(int64_t to) {
  const uint32_t by = (uint32_t)(distance(to, offset) / 1000);
  offset = to;
  stepBack = false;
  return {Result::Corrected, by};
}

}  // namespace

void reset() {
  known = stepBack = false;
  offset = stepBackTo = 0;
}

Offer offer(int64_t epochMs, uint64_t ticks) {
  const int64_t now = epochMs - (int64_t)ticks * MS_PER_TICK;
  if (!known) {
    known = true;
    offset = now;
    return {Result::First, 0};
  }
  if (now > offset + SLACK_MS) return correct(now);
  if (now >= offset - SLACK_MS) {
    stepBack = false;
    return {Result::Ignored, 0};
  }
  // Two that agree: the later one of both waited less, so it is the better one.
  if (stepBack && distance(now, stepBackTo) <= SLACK_MS) return correct(now > stepBackTo ? now : stepBackTo);
  stepBack = true;
  stepBackTo = now;
  return {Result::Ignored, 0};
}

uint32_t at(uint64_t ticks) {
  return known ? (uint32_t)((offset + (int64_t)ticks * MS_PER_TICK) / 1000) : 0;
}

bool parse(const char* s, size_t len, int64_t& epochMs) {
  static const char SHAPE[] = "0000-00-00T00:00:00.000Z";  // 0 = any digit
  if (len != sizeof SHAPE - 1) return false;
  for (size_t i = 0; i < len; ++i)
    if (SHAPE[i] == '0' ? (s[i] < '0' || s[i] > '9') : s[i] != SHAPE[i]) return false;
  const int y = digits(s, 4), mo = digits(s + 5, 2), d = digits(s + 8, 2);
  const int h = digits(s + 11, 2), mi = digits(s + 14, 2), sec = digits(s + 17, 2);
  if (y < YEAR_MIN || y > YEAR_MAX || mo < 1 || mo > 12 || d < 1 || d > daysIn(y, mo)) return false;
  if (h > 23 || mi > 59 || sec > 59) return false;
  epochMs = ((int64_t)daysFromCivil(y, mo, d) * 86400 + h * 3600 + mi * 60 + sec) * 1000 + digits(s + 20, 3);
  return true;
}

void format(char* out, uint32_t epochS) {
  int y, m, d;
  civilFromDays((int32_t)(epochS / 86400), y, m, d);
  const unsigned s = epochS % 86400;
  // Every value in its range, for the compiler too: it checks that the text fits.
  snprintf(out, TEXT, "%04u-%02u-%02uT%02u:%02u:%02uZ", (unsigned)y % 10000, (unsigned)m % 100, (unsigned)d % 100,
           s / 3600 % 100, s / 60 % 60, s % 60);
}

}  // namespace clk

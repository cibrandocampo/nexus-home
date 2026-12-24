// The board's date. It has no clock of its own: clients send theirs with a request (header Nexus-Time) and
// the date is kept as an offset from the garage core's ticks, corrected by every later one.
//
// No function here takes a lock: garage.cpp owns the only one and calls offer() inside it, because at() also
// runs inside the timer interrupt.
#pragma once
#include <Arduino.h>

namespace clk {

constexpr size_t TEXT = 21;  // format(): "2026-12-23T17:00:00Z" and the terminator

enum class Result : uint8_t {
  Ignored,    // the board was right, or the time offered is not trusted yet
  First,      // the board had no date
  Corrected,
};
struct Offer {
  Result   result;
  uint32_t byS;  // Corrected: how far off the board was, in whole seconds
};

void reset();  // as after a boot: no date

// The current time as a client gives it, at tick `ticks`. A request can wait before the board reads it (a WiFi
// scan, a page load), so a time can be old but never early: one ahead of the board is taken at once, one
// behind only when the next one agrees with it.
Offer offer(int64_t epochMs, uint64_t ticks);

uint32_t at(uint64_t ticks);  // the date of a tick, in seconds since 1970; 0 = the board has no date

// "2026-12-23T17:00:00.123Z", exactly: false for anything else, or outside 2024-2099.
bool parse(const char* s, size_t len, int64_t& epochMs);
void format(char* out, uint32_t epochS);  // out: TEXT bytes

}  // namespace clk

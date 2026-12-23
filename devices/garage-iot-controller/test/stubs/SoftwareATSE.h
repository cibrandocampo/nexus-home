// The WiFi module's random generator: fails the next `failures` calls, as the real one does (it returns 0
// and leaves the buffer untouched).
#pragma once
#include "Arduino.h"

struct FakeATSE {
  int      failures = 0;
  int      calls = 0;
  uint32_t next = 0x1a2b3c4d;
  int random(uint8_t* data, size_t length) {
    ++calls;
    if (failures > 0) {
      --failures;
      return 0;
    }
    memcpy(data, &next, length);
    ++next;
    return 1;
  }
};
inline FakeATSE SATSE;

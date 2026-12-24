// An id drawn at every start of the board, so its clients can tell one run from the next without any clock.
#pragma once
#include <Arduino.h>

namespace bootid {

// Draws the id. Once per start, after the WiFi module answers (its hardware random generator is the source).
void begin();
const char* get();  // 8 lowercase hex characters; "00000000" before begin()

}  // namespace bootid

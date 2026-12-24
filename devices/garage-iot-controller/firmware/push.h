// State push: the board sends its complete state to the platform (settings' hub_url) on every change,
// so the platform does not have to poll it. Bounded cost per attempt (one connection, one write, about
// 1 s at most), back-off on failures, and the current state is retried until one push succeeds.
#pragma once
#include <Arduino.h>
#include "api.h"

namespace push {

constexpr size_t BODY_MAX = 720;  // the JSON sent, terminator included: the widest state fits (host test)
constexpr int      CONNECT_TIMEOUT_MS = 800;   // the module gives up connecting after this...
constexpr int      CONNECT_WAIT_MS = CONNECT_TIMEOUT_MS + 500;  // ...and the board waits this for its answer
constexpr uint32_t ANSWER_MS = 1000;           // the status line must arrive within this from the start
constexpr uint32_t BACKOFF_MAX_S = 60;         // after a failure: 5, 10, 20, 40, then 60 s

// One step, from the main loop while the web server is between requests. Sends at most one push.
void loop();

// For GET /state: "off" (nothing to push to, or not possible now), "ok" or "failing".
api::Push status();

// Seconds to wait after `fails` consecutive failures.
uint32_t backoffS(uint32_t fails);

#ifdef HOST_TEST
void testReset();  // as after a reset
#endif

}  // namespace push

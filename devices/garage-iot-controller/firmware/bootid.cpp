#include "bootid.h"
#include "settings.h"
#include <SoftwareATSE.h>

#ifndef HOST_TEST
#include <DataFlashBlockDevice.h>
#endif

namespace bootid {
namespace {

#ifndef BOOT_ID_COUNTER  // bench test builds only (make upload flags=-DBOOT_ID_COUNTER=1): as if the module gave no number
#define BOOT_ID_COUNTER 0
#endif
constexpr int ATTEMPTS = BOOT_ID_COUNTER ? 0 : 3;

char text[9] = "00000000";

// The fallback when the module gives no random number: a count of the starts that needed it, in a data flash
// block of its own, right after the settings'.
constexpr uint32_t BLOCK_AT = settings::FLASH_END;
constexpr uint32_t MAGIC = 0x424F4F54;  // "BOOT"
struct Counter {
  uint32_t magic;
  uint32_t count;
  uint32_t check;  // ~count
};
static_assert(BLOCK_AT >= settings::FLASH_END && BLOCK_AT % settings::FLASH_BLOCK == 0,
              "the boot counter must stay out of the settings' blocks");

#ifdef HOST_TEST
bool read(Counter& c) { memcpy(&c, settings::testFlash() + BLOCK_AT, sizeof c); return true; }
bool write(const Counter& c) {
  memset(settings::testFlash() + BLOCK_AT, 0xFF, settings::FLASH_BLOCK);
  memcpy(settings::testFlash() + BLOCK_AT, &c, sizeof c);
  return true;
}
#else
DataFlashBlockDevice& df() { return DataFlashBlockDevice::getInstance(); }
bool read(Counter& c) { return df().read(&c, BLOCK_AT, sizeof c) == 0; }
bool write(const Counter& c) {
  return df().erase(BLOCK_AT, settings::FLASH_BLOCK) == 0 && df().program(&c, BLOCK_AT, sizeof c) == 0;
}
#endif

uint32_t counted() {
  Counter c;
  const bool good = read(c) && c.magic == MAGIC && c.check == ~c.count;
  const uint32_t count = good ? c.count + 1 : 1;
  if (!write({MAGIC, count, ~count})) Serial.println("[boot] the boot counter could not be written");
  return count;
}

}  // namespace

void begin() {
  uint32_t id = 0;
  bool     drawn = false;
  for (int i = 0; i < ATTEMPTS && !drawn; ++i) drawn = SATSE.random((uint8_t*)&id, sizeof id) == 1;
  if (!drawn) {
    id = counted();
    Serial.println("[boot] no random number from the WiFi module: boot id from the counter");
  }
  snprintf(text, sizeof text, "%08lx", (unsigned long)id);
  Serial.print("[boot] boot id ");
  Serial.println(text);
}

const char* get() { return text; }

}  // namespace bootid

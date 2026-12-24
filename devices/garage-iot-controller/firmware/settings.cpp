#include "settings.h"
#include "config.h"

#ifndef HOST_TEST
#include <DataFlashBlockDevice.h>
#endif

namespace settings {
namespace {

// Two 1 KB data flash blocks used in turn: a save writes the block not holding the current copy,
// so a power cut during a save leaves the previous settings intact.
constexpr uint32_t MAGIC = 0x47415233;  // "GAR3": since 2.1.0 (hub URL for the state push)
constexpr uint32_t BLOCK = FLASH_BLOCK;
constexpr uint32_t SLOTS = FLASH_END / BLOCK;

struct Record {
  uint32_t magic;
  uint32_t seq;   // higher = newer
  Data     data;
  uint32_t crc;   // over everything before it
};
static_assert(sizeof(Record) <= BLOCK, "settings record must fit in one flash block");

// Older formats. Read once after the update; the next save writes the current format to the other
// block, so the old copy stays as a fallback until then.
constexpr uint32_t MAGIC_V2 = 0x47415232;  // "GAR2": 2.0.3-2.0.7 (light timer and night level)
struct DataV2 {
  char     ssid[33];
  char     password[64];
  char     token[65];
  char     name[33];
  uint16_t openS;
  uint16_t closeS;
  uint16_t lightS;
  uint16_t nightLevel;
  uint8_t  display;
};
struct RecordV2 {
  uint32_t magic;
  uint32_t seq;
  DataV2   data;
  uint32_t crc;
};

constexpr uint32_t MAGIC_V1 = 0x47415231;  // "GAR1": 2.0.0-2.0.2
struct DataV1 {
  char     ssid[33];
  char     password[64];
  char     token[65];
  char     name[33];
  uint16_t openS;
  uint16_t closeS;
};
struct RecordV1 {
  uint32_t magic;
  uint32_t seq;
  DataV1   data;
  uint32_t crc;
};

Data     cur;
bool     haveStored = false;
uint32_t curSeq = 0;
int      curSlot = -1;

uint32_t crc32(const uint8_t* p, size_t n) {
  uint32_t c = 0xFFFFFFFF;
  while (n--) {
    c ^= *p++;
    for (int k = 0; k < 8; ++k) c = (c >> 1) ^ (0xEDB88320 & (0u - (c & 1)));
  }
  return ~c;
}

template <typename R> uint32_t crcOf(const R& r) { return crc32((const uint8_t*)&r, offsetof(R, crc)); }

bool terminated(const char* s, size_t n) { return memchr(s, 0, n) != nullptr; }

uint16_t clampTo(uint16_t v, uint16_t lo, uint16_t hi) { return v < lo ? lo : v > hi ? hi : v; }

// Ranges have narrowed over time: a stored value outside the current one must not lose the WiFi settings.
void clampRanges(Data& d) {
  d.openS = clampTo(d.openS, OPEN_MIN_S, OPEN_MAX_S);
  d.closeS = clampTo(d.closeS, CLOSE_MIN_S, CLOSE_MAX_S);
  d.lightS = clampTo(d.lightS, LIGHT_MIN_S, LIGHT_MAX_S);
  d.nightLevel = clampTo(d.nightLevel, NIGHT_MIN, NIGHT_MAX);
  d.display = d.display ? 1 : 0;
}

// Reads 1 to maxDigits decimal digits (no sign) as a number up to max; advances p.
bool number(const char*& p, size_t maxDigits, unsigned long max, unsigned long& out) {
  size_t n = 0;
  out = 0;
  while (*p >= '0' && *p <= '9' && n < maxDigits) {
    out = out * 10 + (unsigned long)(*p++ - '0');
    ++n;
  }
  return n > 0 && !(*p >= '0' && *p <= '9') && out <= max;
}

#ifdef HOST_TEST
uint8_t flash[FLASH_END + BLOCK];  // and the block of bootid.cpp
bool readSlot(int slot, void* r, size_t n) { memcpy(r, flash + slot * BLOCK, n); return true; }
bool writeSlot(int slot, const void* r, size_t n) {
  memset(flash + slot * BLOCK, 0xFF, BLOCK);
  memcpy(flash + slot * BLOCK, r, n);
  return true;
}
#else
DataFlashBlockDevice& df() { return DataFlashBlockDevice::getInstance(); }
bool readSlot(int slot, void* r, size_t n) { return df().read(r, slot * BLOCK, n) == 0; }
bool writeSlot(int slot, const void* r, size_t n) {
  return df().erase(slot * BLOCK, BLOCK) == 0 && df().program(r, slot * BLOCK, n) == 0;
}
#endif

// Takes d as the current settings when it is valid and newer than what was read so far.
void consider(Data d, uint32_t seq, int slot) {
  clampRanges(d);
  if (validate(d)) return;
  if (curSlot < 0 || seq > curSeq) {
    cur = d;
    curSeq = seq;
    curSlot = slot;
    haveStored = true;
  }
}

Data fromV2(const DataV2& v) {
  Data d = defaults();
  memcpy(d.ssid, v.ssid, sizeof d.ssid);
  memcpy(d.password, v.password, sizeof d.password);
  memcpy(d.token, v.token, sizeof d.token);
  memcpy(d.name, v.name, sizeof d.name);
  d.openS = v.openS;
  d.closeS = v.closeS;
  d.lightS = v.lightS;
  d.nightLevel = v.nightLevel;
  d.display = v.display;
  return d;
}

Data fromV1(const DataV1& v) {
  Data d = defaults();
  memcpy(d.ssid, v.ssid, sizeof d.ssid);
  memcpy(d.password, v.password, sizeof d.password);
  memcpy(d.token, v.token, sizeof d.token);
  memcpy(d.name, v.name, sizeof d.name);
  d.openS = v.openS;
  d.closeS = v.closeS;
  return d;
}

// Writes a record to the block not holding the current copy and reads it back.
template <typename R> bool writeRecord(R& r, uint32_t magic) {
  r.magic = magic;
  r.seq = curSeq + 1;
  r.crc = crcOf(r);
  const int slot = curSlot < 0 ? 0 : (curSlot + 1) % SLOTS;
  if (!writeSlot(slot, &r, sizeof r)) return false;
  R check;
  if (!readSlot(slot, &check, sizeof check) || memcmp(&check, &r, sizeof r) != 0) return false;
  curSeq = r.seq;
  curSlot = slot;
  return true;
}

}  // namespace

Data defaults() {
  Data d;
  memset(&d, 0, sizeof d);
  strcpy(d.name, "Garage");
  d.openS = cfg::DOOR_TRAVEL_MS / 1000;
  d.closeS = cfg::DOOR_CLOSE_TIMEOUT_MS / 1000;
  d.lightS = cfg::LIGHT_DEFAULT_S;
  d.nightLevel = cfg::NIGHT_LEVEL_DEFAULT;
  d.display = 1;
  return d;
}

bool validHubUrl(const char* url) {
  if (!url[0]) return true;  // push off
  if (strlen(url) >= sizeof Data::hubUrl) return false;
  for (const char* p = url; *p; ++p)
    if (*p <= ' ' || *p > '~') return false;  // goes into an HTTP request line: printable, no spaces
  if (strncmp(url, "http://", 7) != 0) return false;
  const char* p = url + 7;
  unsigned long v;
  for (int octet = 0; octet < 4; ++octet) {
    if (octet && *p++ != '.') return false;
    if (!number(p, 3, 255, v)) return false;
  }
  if (*p == ':') {
    ++p;
    if (!number(p, 5, 65535, v) || v == 0) return false;
  }
  return *p == '/';
}

const char* validate(const Data& d) {
  if (!terminated(d.ssid, sizeof d.ssid) || !terminated(d.password, sizeof d.password) ||
      !terminated(d.token, sizeof d.token) || !terminated(d.name, sizeof d.name) ||
      !terminated(d.hubUrl, sizeof d.hubUrl))
    return "too_long";
  if (!d.name[0]) return "invalid_name";
  if (d.ssid[0] && strlen(d.password) > 0 && strlen(d.password) < 8) return "invalid_password";  // WPA2 minimum
  const size_t t = strlen(d.token);
  if (t && t < TOKEN_MIN) return "invalid_token";
  for (const char* p = d.token; *p; ++p)
    if (*p <= ' ' || *p > '~') return "invalid_token";  // sent in an HTTP header
  if (d.openS < OPEN_MIN_S || d.openS > OPEN_MAX_S) return "invalid_open_time";
  if (d.closeS < CLOSE_MIN_S || d.closeS > CLOSE_MAX_S) return "invalid_close_time";
  if (d.lightS < LIGHT_MIN_S || d.lightS > LIGHT_MAX_S) return "invalid_light_time";
  if (d.nightLevel < NIGHT_MIN || d.nightLevel > NIGHT_MAX) return "invalid_night_level";
  if (d.display > 1) return "invalid_display";
  if (!validHubUrl(d.hubUrl)) return "invalid_hub_url";
  return nullptr;
}

void begin() {
  cur = defaults();
  haveStored = false;
  curSlot = -1;
  curSeq = 0;
  for (int slot = 0; slot < (int)SLOTS; ++slot) {
    Record r;
    if (readSlot(slot, &r, sizeof r) && r.magic == MAGIC && r.crc == crcOf(r)) consider(r.data, r.seq, slot);
  }
  if (haveStored) return;
  // No copy in the current format: take the newest one in an older format, new fields at their defaults.
  for (int slot = 0; slot < (int)SLOTS; ++slot) {
    RecordV2 r;
    if (readSlot(slot, &r, sizeof r) && r.magic == MAGIC_V2 && r.crc == crcOf(r)) consider(fromV2(r.data), r.seq, slot);
  }
  if (haveStored) return;
  for (int slot = 0; slot < (int)SLOTS; ++slot) {
    RecordV1 r;
    if (readSlot(slot, &r, sizeof r) && r.magic == MAGIC_V1 && r.crc == crcOf(r)) consider(fromV1(r.data), r.seq, slot);
  }
}

bool save(const Data& d) {
  if (validate(d)) return false;
  Record r;
  memset(&r, 0, sizeof r);  // padding included in the CRC: keep it deterministic
  r.data = d;
  if (!writeRecord(r, MAGIC)) return false;
  cur = d;
  haveStored = true;
  return true;
}

const Data& get() { return cur; }
bool        configured() { return cur.ssid[0] != 0; }
bool        stored() { return haveStored; }

#ifdef HOST_TEST
// Test hook: lets the host test corrupt or wipe the simulated flash.
uint8_t* testFlash() { return flash; }

bool testSaveV1(const Data& d) {
  RecordV1 r;
  memset(&r, 0, sizeof r);
  memcpy(r.data.ssid, d.ssid, sizeof r.data.ssid);
  memcpy(r.data.password, d.password, sizeof r.data.password);
  memcpy(r.data.token, d.token, sizeof r.data.token);
  memcpy(r.data.name, d.name, sizeof r.data.name);
  r.data.openS = d.openS;
  r.data.closeS = d.closeS;
  return writeRecord(r, MAGIC_V1);
}

bool testSaveV2(const Data& d) {
  RecordV2 r;
  memset(&r, 0, sizeof r);
  memcpy(r.data.ssid, d.ssid, sizeof r.data.ssid);
  memcpy(r.data.password, d.password, sizeof r.data.password);
  memcpy(r.data.token, d.token, sizeof r.data.token);
  memcpy(r.data.name, d.name, sizeof r.data.name);
  r.data.openS = d.openS;
  r.data.closeS = d.closeS;
  r.data.lightS = d.lightS;
  r.data.nightLevel = d.nightLevel;
  r.data.display = d.display;
  return writeRecord(r, MAGIC_V2);
}
#endif

}  // namespace settings

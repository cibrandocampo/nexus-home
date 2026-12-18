// Bench probe of the WiFi module's network scan (T038, docs/plans/wifi-network-picker.md).
// Standalone: no firmware code. Prints the raw AT replies (escaped) with their timing, over two boots:
// boot 1 (after an upload or a power cut) scans as a station and with an access point up, then resets
// the main chip with the access point still up; boot 2 sees what mode the module kept.
// Run it with the one-container upload + capture command of the task; it waits up to 20 s for the reader.
#include <WiFiS3.h>

namespace {

constexpr uint32_t MAGIC = 0x5CA4B0B5;
constexpr uint32_t GIVE_UP_MS = 15000;

// Boot marker in the VBATT backup registers (last 5 of 512 bytes): kept across NVIC_SystemReset(), unlike
// .noinit RAM, which the UNO R4 bootloader overwrites on every reset (seen on the bench).
constexpr int MARK_AT = 507;

uint32_t markMagic() {
  uint32_t v = 0;
  for (int i = 0; i < 4; ++i) v |= (uint32_t)R_SYSTEM->VBTBKR[MARK_AT + i] << (8 * i);
  return v;
}

void mark(uint32_t magic, uint8_t boots) {
  R_SYSTEM->PRCR = 0xA502;  // unlock PRC1 (VBATT registers)
  for (int i = 0; i < 4; ++i) R_SYSTEM->VBTBKR[MARK_AT + i] = (uint8_t)(magic >> (8 * i));
  R_SYSTEM->VBTBKR[MARK_AT + 4] = boots;
  R_SYSTEM->PRCR = 0xA500;
}

char buf[6144];  // one raw reply; nothing is printed while it is being read
size_t len = 0;
bool truncated = false;
int step = 0;

void heading(const char* what) {
  Serial.print("== step ");
  Serial.print(++step);
  Serial.print(": ");
  Serial.println(what);
}

void put(char c) {
  if (len < sizeof buf) buf[len++] = c;
  else truncated = true;
}

bool endsWith(const char* s) {
  const size_t n = strlen(s);
  return len >= n && memcmp(buf + len - n, s, n) == 0;
}

// Reads bytes until done() says the reply is complete, or GIVE_UP_MS pass. Returns false on give-up.
template <typename Done>
bool readReply(uint32_t start, Done done) {
  while (millis() - start < GIVE_UP_MS) {
    while (Serial2.available()) {
      put((char)Serial2.read());
      if (done()) return true;
    }
  }
  return false;
}

void printEscaped() {
  Serial.print("<<<");
  for (size_t i = 0; i < len; ++i) {
    const unsigned char c = (unsigned char)buf[i];
    if (c == '\\') Serial.print("\\\\");
    else if (c == '\r') Serial.print("\\r");
    else if (c == '\n') Serial.print("\\n");
    else if (c < 0x20 || c > 0x7e) {
      char hex[5];
      snprintf(hex, sizeof hex, "\\x%02x", c);
      Serial.print(hex);
    } else Serial.print((char)c);
  }
  Serial.println(">>>");
}

// Sends one raw AT command and prints its whole reply. For +WIFISCAN the reply is read by its
// "<len>|" prefix, then the trailing OK; for anything else up to OK or ERROR.
void raw(const char* cmd) {
  while (Serial2.available()) Serial2.read();  // stale bytes
  len = 0;
  truncated = false;
  Serial2.print(cmd);
  Serial2.print("\r\n");
  const uint32_t start = millis();
  bool ok;
  if (strcmp(cmd, "AT+WIFISCAN") == 0) {
    // Either a bare "OK\r\n" (no network) or "+WIFISCAN: <n>|" + n bytes + "OK\r\n".
    long need = -1;
    size_t bodyStart = 0;
    ok = readReply(start, [&]() {
      if (need < 0) {
        if (len == 4 && memcmp(buf, "OK\r\n", 4) == 0) return true;
        if (buf[len - 1] == '|' && len > 11 && memcmp(buf, "+WIFISCAN: ", 11) == 0) {
          need = atol(buf + 11);
          bodyStart = len;
        }
        return false;
      }
      return (long)(len - bodyStart) >= need + 4 && endsWith("OK\r\n");
    });
  } else {
    ok = readReply(start, []() { return endsWith("OK\r\n") || endsWith("ERROR\r\n"); });
  }
  const uint32_t ms = millis() - start;
  Serial.print(cmd);
  Serial.print(ok ? " -> " : " -> GAVE UP after ");
  Serial.print(ms);
  Serial.print(" ms, ");
  Serial.print(len);
  Serial.println(truncated ? " bytes (TRUNCATED)" : " bytes");
  printEscaped();
}

// Mode change through the library, as readMac() does in firmware/net.cpp: it consumes its own OK.
void setMode(int mode) {
  std::string res;
  const uint32_t start = millis();
  const bool ok = modem.write(std::string(PROMPT(_MODE)), res, "%s%d\r\n", CMD_WRITE(_MODE), mode);
  Serial.print("modem.write AT+WIFIMODE=");
  Serial.print(mode);
  Serial.print(ok ? " -> ok, " : " -> FAILED, ");
  Serial.print(millis() - start);
  Serial.println(" ms");
}

void libraryCalls() {
  heading("library calls");
  Serial.print("WiFi.firmwareVersion() = ");
  Serial.println(WiFi.firmwareVersion());
  Serial.print("WiFi.status() = ");
  Serial.println(WiFi.status());
}

}  // namespace

void setup() {
  const bool fresh = markMagic() != MAGIC;
  const uint8_t boot = fresh ? 1 : R_SYSTEM->VBTBKR[MARK_AT + 4] + 1;
  mark(MAGIC, boot);
  const bool kept = markMagic() == MAGIC && R_SYSTEM->VBTBKR[MARK_AT + 4] == boot;
  const uint8_t cause = R_SYSTEM->RSTSR1;  // bit 2 = software reset
  const uint8_t cause0 = R_SYSTEM->RSTSR0; // bit 0 = power-on

  Serial.begin(115200);
  const uint32_t waitStart = millis();
  while (millis() - waitStart < 20000) {
    Serial.println("probe ready, send g");
    const uint32_t s = millis();
    bool go = false;
    while (millis() - s < 1000)
      if (Serial.available() && Serial.read() == 'g') go = true;
    if (go) break;
  }

  heading("boot");
  Serial.print("boot ");
  Serial.print(boot);
  Serial.print(fresh ? " (no marker: upload or power cut)" : " (marker kept: reset)");
  Serial.print(", RSTSR0=0x");
  Serial.print(cause0, HEX);
  Serial.print(" RSTSR1=0x");
  Serial.println(cause, HEX);
  if (!kept) {
    Serial.println("the boot marker cannot be written: stopping (no reset)");
    return;
  }
  if (boot > 2) {
    Serial.println("unexpected boot count: stopping");
    mark(0, 0);
    return;
  }

  heading("module mode");
  Serial2.begin(115200);
  delay(100);
  Serial.println("before modem.begin() (no soft reset of the module yet):");
  raw("AT+WIFIMODE?");
  modem.begin();  // sends AT+SOFTRESETWIFI, as every WiFi library call does first
  Serial.println("after modem.begin():");
  raw("AT+WIFIMODE?");

  if (boot == 1) {
    heading("station scans");
    setMode(1);
    raw("AT+WIFISCAN");
    raw("AT+WIFISCAN");
    raw("AT+WIFISCAN");

    heading("scan with the access point up");
    const uint32_t s = millis();
    const uint8_t st = WiFi.beginAP("garage-probe");
    Serial.print("WiFi.beginAP(\"garage-probe\") = ");
    Serial.print(st);
    Serial.print(" (WL_AP_LISTENING = ");
    Serial.print(WL_AP_LISTENING);
    Serial.print("), ");
    Serial.print(millis() - s);
    Serial.println(" ms");
    raw("AT+GETSOFTAPSSID?");
    raw("AT+IPSOFTAP?");
    raw("AT+WIFISCAN");
    raw("AT+WIFIMODE?");
    raw("AT+GETSOFTAPSSID?");
    setMode(2);
    Serial.print("WiFi.status() = ");
    Serial.println(WiFi.status());
    raw("AT+WIFIMODE?");
    raw("AT+GETSOFTAPSSID?");
    raw("AT+IPSOFTAP?");
  }

  libraryCalls();

  if (boot == 1) {
    heading("reset with the access point up");
    Serial.println("NVIC_SystemReset()");
    Serial.flush();
    delay(100);
    NVIC_SystemReset();
  }
  mark(0, 0);  // the next run starts at boot 1
  Serial.println("probe done");
}

void loop() {}

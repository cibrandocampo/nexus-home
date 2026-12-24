#include "api.h"
#include "bootid.h"
#include "clock.h"
#include "config.h"
#include <stdarg.h>

namespace api {
namespace {

const char* b(bool v) { return v ? "true" : "false"; }

// Writes an answer piece by piece straight into its buffer: one snprintf with everything needed too much of
// the 1 KB stack. `len` counts what the whole text takes, also past the end, as snprintf does.
struct Json {
  char*  out;
  size_t n;
  size_t len = 0;

  __attribute__((format(printf, 2, 3))) void add(const char* format, ...) {
    va_list args;
    va_start(args, format);
    len += vsnprintf(len < n ? out + len : nullptr, len < n ? n - len : 0, format, args);
    va_end(args);
  }
  void date(uint32_t at) {  // null: the board did not know the date
    if (!at) return add("null");
    char text[clk::TEXT];
    clk::format(text, at);
    add("\"%s\"", text);
  }
};

}  // namespace

size_t esc(char* out, size_t n, const char* s) {
  size_t k = 0;
  for (; *s && k + 7 < n; ++s) {
    const unsigned char c = (unsigned char)*s;
    if (c == '"' || c == '\\') { out[k++] = '\\'; out[k++] = (char)c; }
    else if (c < 0x20) k += snprintf(out + k, n - k, "\\u%04x", c);
    else out[k++] = (char)c;
  }
  out[k] = 0;
  return k;
}

size_t stateJson(char* out, size_t n, const garage::State& s, bool display, const Network& wifi, const Push& push) {
  Json o{out, n};
  o.add("{\"rev\":%lu,\"boot_id\":\"%s\",\"uptime_s\":%lu,\"time\":", (unsigned long)s.rev, bootid::get(), (unsigned long)s.uptimeS);
  o.date(s.now);
  o.add(",\"booted_at\":");
  o.date(s.bootedAt);
  o.add(",\"door\":{\"state\":\"%s\",\"moving\":%s,\"sensor_closed\":%s,\"close_failed\":%s,\"stopped\":\"%s\",\"since_s\":%lu,",
        garage::name(s.door), b(s.door == garage::Door::Opening || s.door == garage::Door::Closing), b(s.sensorClosed),
        b(s.closeFailed), garage::name(s.stopped), (unsigned long)s.doorSinceS);
  o.add("\"changed_at\":");
  o.date(s.doorChangedAt);
  o.add(",\"last_source\":\"%s\"},\"light\":{\"state\":\"%s\",\"timed\":%s,\"remaining_s\":%lu,\"off_at\":", garage::name(s.doorSource),
        s.light ? "on" : "off", b(s.lightTimed), (unsigned long)s.lightRemainingS);
  o.date(s.now && s.lightTimed ? s.now + s.lightRemainingS : 0);
  o.add("},\"night\":%s,\"light_level\":%u,\"button\":%s,\"display\":%s,", b(s.night), (unsigned)s.lightLevel, b(s.button), b(display));
  char ssid[2 * sizeof settings::Data::ssid];
  esc(ssid, sizeof ssid, wifi.ssid);
  o.add("\"wifi\":{\"ip\":\"%s\",\"rssi\":%d,\"ssid\":\"%s\"},", wifi.ip, wifi.rssi, ssid);
  o.add("\"push\":{\"state\":\"%s\",\"fails\":%lu}}", push.state, (unsigned long)push.fails);
  return o.len;
}

size_t logEntryJson(char* out, size_t n, uint32_t seq, const garage::LogEntry& e) {
  Json o{out, n};
  o.add("{\"seq\":%lu,\"t\":%lu,\"at\":", (unsigned long)seq, (unsigned long)e.t);
  o.date(e.at);
  o.add(",\"event\":\"%s\",\"source\":\"%s\",\"reason\":\"%s\",\"value\":%lu}", garage::name(e.event), garage::name(e.source),
        garage::name(e.reason), (unsigned long)e.value);
  return o.len;
}

size_t logHeadJson(char* out, size_t n, const garage::State& s) {
  Json o{out, n};
  o.add("{\"boot_id\":\"%s\",\"uptime_s\":%lu,\"time\":", bootid::get(), (unsigned long)s.uptimeS);
  o.date(s.now);
  o.add(",\"events\":[");
  return o.len;
}

size_t infoJson(char* out, size_t n, const Info& i) {
  char name[2 * sizeof settings::Data::name];
  esc(name, sizeof name, i.name);
  return snprintf(out, n,
                  "{\"id\":\"%s\",\"name\":\"%s\",\"mode\":\"%s\",\"manufacturer\":\"nexusHome\","
                  "\"model\":\"Garage IoT Controller (UNO R4 WiFi)\",\"sw_version\":\"%s\",\"modem_fw\":\"%s\",\"reset_reason\":\"%s\","
                  "\"api\":\"v1\",\"mac\":\"%s\",\"hostname\":\"%s\",\"auth\":%s,\"push\":true,"
                  "\"entities\":["
                  "{\"id\":\"door\",\"type\":\"cover\",\"device_class\":\"garage\",\"state\":\"door.state\","
                  "\"commands\":[\"open\",\"close\",\"stop\",\"toggle\"]},"
                  "{\"id\":\"light\",\"type\":\"light\",\"state\":\"light.state\","
                  "\"commands\":[\"on\",\"off\",\"toggle\"]},"
                  "{\"id\":\"door_problem\",\"type\":\"binary_sensor\",\"device_class\":\"problem\","
                  "\"state\":\"door.close_failed\"},"
                  "{\"id\":\"night\",\"type\":\"binary_sensor\",\"state\":\"night\"},"
                  "{\"id\":\"light_level\",\"type\":\"sensor\",\"state\":\"light_level\"},"
                  "{\"id\":\"rssi\",\"type\":\"sensor\",\"device_class\":\"signal_strength\","
                  "\"unit\":\"dBm\",\"state\":\"wifi.rssi\"}]}",
                  i.id, name, i.mode, FW_VERSION, i.modemFw, i.resetReason, i.mac, i.id, b(i.auth));
}

size_t networkJson(char* out, size_t n, const scan::Net& net) {
  char ssid[6 * sizeof net.ssid + 8];  // every byte may become \u00XX
  esc(ssid, sizeof ssid, net.ssid);
  Json o{out, n};
  o.add("{\"ssid\":\"%s\",\"rssi\":%d,\"secure\":%s}", ssid, net.rssi, b(net.secure));
  return o.len;
}

size_t networksTailJson(char* out, size_t n, const scan::Table& t, uint32_t now, uint32_t date) {
  Json o{out, n};
  const uint32_t age = (now - t.at) / 1000;
  if (t.valid) o.add("],\"age_s\":%lu,\"scanned_at\":", (unsigned long)age);
  else o.add("],\"age_s\":null,\"scanned_at\":");
  o.date(t.valid && date ? date - age : 0);
  o.add("}");
  return o.len;
}

size_t settingsJson(char* out, size_t n, const settings::Data& d, bool showToken, bool stored, bool wifiTrying) {
  char text[2 * sizeof d.hubUrl];  // the longest of the texts, one at a time
  Json o{out, n};
  esc(text, 2 * sizeof d.name, d.name);
  o.add("{\"name\":\"%s\"", text);
  esc(text, 2 * sizeof d.ssid, d.ssid);
  o.add(",\"wifi_ssid\":\"%s\",\"wifi_password_set\":%s,\"token_set\":%s", text, b(d.password[0] != 0), b(d.token[0] != 0));
  if (showToken && d.token[0]) {
    esc(text, 2 * sizeof d.token, d.token);
    o.add(",\"token\":\"%s\"", text);
  }
  o.add(",\"open_s\":%u,\"close_s\":%u,\"light_s\":%u,\"night_level\":%u,\"display\":%s", d.openS, d.closeS, d.lightS, d.nightLevel,
        b(d.display));
  esc(text, sizeof text, d.hubUrl);
  o.add(",\"hub_url\":\"%s\",\"stored\":%s,\"wifi_trying\":%s}", text, b(stored), b(wifiTrying));
  return o.len;
}

bool settingsDiff(const settings::Data& a, const settings::Data& b) {
  return strcmp(a.ssid, b.ssid) || strcmp(a.password, b.password) || strcmp(a.name, b.name) ||
         strcmp(a.token, b.token) || a.openS != b.openS || a.closeS != b.closeS || a.lightS != b.lightS ||
         a.nightLevel != b.nightLevel || a.display != b.display || strcmp(a.hubUrl, b.hubUrl);
}

}  // namespace api

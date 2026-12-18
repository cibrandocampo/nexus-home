#include "api.h"
#include "config.h"

namespace api {
namespace {

const char* b(bool v) { return v ? "true" : "false"; }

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
  const bool moving = s.door == garage::Door::Opening || s.door == garage::Door::Closing;
  char ssid[2 * sizeof settings::Data::ssid];
  esc(ssid, sizeof ssid, wifi.ssid);
  return snprintf(out, n,
                  "{\"rev\":%lu,\"uptime_s\":%lu,"
                  "\"door\":{\"state\":\"%s\",\"moving\":%s,\"sensor_closed\":%s,\"close_failed\":%s,\"stopped\":\"%s\",\"since_s\":%lu,\"last_source\":\"%s\"},"
                  "\"light\":{\"state\":\"%s\",\"timed\":%s,\"remaining_s\":%lu},"
                  "\"night\":%s,\"light_level\":%u,\"button\":%s,\"display\":%s,"
                  "\"wifi\":{\"ip\":\"%s\",\"rssi\":%d,\"ssid\":\"%s\"},"
                  "\"push\":{\"state\":\"%s\",\"fails\":%lu}}",
                  (unsigned long)s.rev, (unsigned long)s.uptimeS, garage::name(s.door), b(moving), b(s.sensorClosed), b(s.closeFailed), garage::name(s.stopped),
                  (unsigned long)s.doorSinceS, garage::name(s.doorSource), s.light ? "on" : "off", b(s.lightTimed),
                  (unsigned long)s.lightRemainingS, b(s.night), (unsigned)s.lightLevel, b(s.button), b(display), wifi.ip, wifi.rssi, ssid,
                  push.state, (unsigned long)push.fails);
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

bool settingsDiff(const settings::Data& a, const settings::Data& b) {
  return strcmp(a.ssid, b.ssid) || strcmp(a.password, b.password) || strcmp(a.name, b.name) ||
         strcmp(a.token, b.token) || a.openS != b.openS || a.closeS != b.closeS || a.lightS != b.lightS ||
         a.nightLevel != b.nightLevel || a.display != b.display || strcmp(a.hubUrl, b.hubUrl);
}

}  // namespace api

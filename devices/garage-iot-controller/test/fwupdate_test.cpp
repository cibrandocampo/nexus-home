// Host test for the update's URL check (fwupdate::fetch). Run with ./run.sh
#include "../firmware/fwupdate.h"
#include <OTAUpdate.h>
#include <WiFiS3.h>
#include <cstdio>
#include <string>

uint32_t fakeMillis;

static int failures = 0;

#define CHECK(cond) \
  do { if (!(cond)) { printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond); ++failures; } } while (0)

static bool is(const char* got, const char* want) {
  return got && want ? strcmp(got, want) == 0 : got == want;
}

static void server(bool refuse, const char* answer = "") {
  fakeNet = FakeNet{};
  fakeNet.refuse = refuse;
  fakeNet.answer = answer;
  otaCalls = FakeOta{};
}

int main() {
  // A server that does not answer: no socket left behind, however many times it is tried (the
  // module has 8), and the connect does not wait for the modem's 10 s.
  server(true);
  for (int i = 0; i < 20; ++i) CHECK(is(fwupdate::fetch("http://10.1.2.3:8000/fw.ota"), "server_unreachable"));
  CHECK(fakeNet.connects == 20);
  CHECK(fakeNet.openSockets == 0);
  CHECK(fakeNet.timeoutMs > 0 && fakeNet.timeoutMs < 10000);
  // WiFiS3 misses the module's "ERROR": the board's own wait is what bounds a failed connect.
  CHECK(fakeNet.waitAtConnect > (size_t)fakeNet.timeoutMs && fakeNet.waitAtConnect <= (size_t)fakeNet.timeoutMs + 1000);
  CHECK(modem.wait == MODEM_TIMEOUT);  // back to normal for every other command
  CHECK(otaCalls.downloads == 0);

  // A file the server does not have: the socket is freed and the download is not started.
  server(false, "HTTP/1.1 404 Not Found\r\n\r\n");
  CHECK(is(fwupdate::fetch("http://10.1.2.3:8000/fw.ota"), "file_not_found"));
  CHECK(fakeNet.openSockets == 0);
  CHECK(otaCalls.downloads == 0);

  // A file it has: the HEAD request goes out in one write, then the module downloads it.
  server(false, "HTTP/1.0 200 OK\r\nContent-Length: 1000\r\n\r\n");
  CHECK(is(fwupdate::fetch("http://10.1.2.3:8000/fw.ota"), nullptr));
  CHECK(fakeNet.writes == 1);
  CHECK(fakeNet.sent == "HEAD /fw.ota HTTP/1.0\r\nHost: 10.1.2.3\r\nConnection: close\r\n\r\n");
  CHECK(fakeNet.openSockets == 0);
  CHECK(otaCalls.downloads == 1);

  // Default port, and a server that closes without a status line.
  server(false, "");
  CHECK(is(fwupdate::fetch("http://updates.lan/fw.ota"), "server_unreachable"));
  CHECK(fakeNet.openSockets == 0);

  // Bad URLs never reach the network.
  server(false);
  CHECK(is(fwupdate::fetch("http://10.1.2.3"), "invalid_url"));
  CHECK(is(fwupdate::fetch("http://10.1.2.3:0/fw.ota"), "invalid_url"));
  CHECK(is(fwupdate::fetch("http:///fw.ota"), "invalid_url"));
  CHECK(is(fwupdate::fetch(("http://10.1.2.3/" + std::string(300, 'a')).c_str()), "invalid_url"));
  CHECK(fakeNet.connects == 0);

  if (failures) {
    printf("%d failure(s)\n", failures);
    return 1;
  }
  printf("fwupdate: all tests passed\n");
  return 0;
}

// WiFiClient stand-in: a scripted server and a record of what the client did with its socket.
#pragma once
#include "Arduino.h"
#include <string>

struct FakeNet {
  bool refuse = false;        // connect() fails
  uint32_t connectMs = 0;     // time connect() takes (a refused or unanswered connection)
  uint32_t answerMs = 0;      // the answer arrives this long after the connection
  std::string answer;         // bytes the server sends back
  int connects = 0;
  int stops = 0;
  int writes = 0;             // write() calls (each one is a modem command on the board)
  int openSockets = 0;        // taken by connect(), even a failed one; freed by stop()
  int timeoutMs = 0;          // last setConnectionTimeout()
  size_t waitAtConnect = 0;   // the board's wait for the module's answer during connect()
  std::string sent;
};
inline FakeNet fakeNet;

// The board's AT channel to the WiFi module: how long it waits for an answer.
#define MODEM_TIMEOUT 10000
struct ModemClass {
  size_t wait = MODEM_TIMEOUT;
  void timeout(size_t ms) { wait = ms; }
};
inline ModemClass modem;

class WiFiClient {
 public:
  void setConnectionTimeout(int ms) { fakeNet.timeoutMs = ms; }
  int connect(const char*, uint16_t) {
    ++fakeNet.connects;
    fakeNet.waitAtConnect = modem.wait;
    if (!hasSocket_) {  // as WiFiS3 1.6.0: getSocket() before connecting, kept when it fails
      hasSocket_ = true;
      ++fakeNet.openSockets;
    }
    pos_ = 0;
    fakeMillis += fakeNet.connectMs;
    connectedAt_ = fakeMillis;
    connected_ = !fakeNet.refuse;
    return connected_ ? 1 : 0;
  }
  size_t write(const uint8_t* buf, size_t size) {
    ++fakeNet.writes;
    fakeNet.sent.append((const char*)buf, size);
    return size;
  }
  size_t print(const char* s) { return write((const uint8_t*)s, strlen(s)); }  // one modem command each
  int available() { return connected_ && answered() ? (int)(fakeNet.answer.size() - pos_) : 0; }
  int read() { return answered() && pos_ < fakeNet.answer.size() ? (unsigned char)fakeNet.answer[pos_++] : -1; }
  uint8_t connected() { return connected_ && (!answered() || pos_ < fakeNet.answer.size()); }
  void stop() {
    ++fakeNet.stops;
    if (hasSocket_) --fakeNet.openSockets;
    hasSocket_ = false;
    connected_ = false;
  }

 private:
  bool hasSocket_ = false;
  bool connected_ = false;
  size_t pos_ = 0;
  uint32_t connectedAt_ = 0;
  bool answered() const { return fakeMillis - connectedAt_ >= fakeNet.answerMs; }
};

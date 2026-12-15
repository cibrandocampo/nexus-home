// WiFiClient stand-in: a scripted server and a record of what the client did with its socket.
#pragma once
#include "Arduino.h"
#include <string>

struct FakeNet {
  bool refuse = false;        // connect() fails
  std::string answer;         // bytes the server sends back
  int connects = 0;
  int writes = 0;             // write() calls (each one is a modem command on the board)
  int openSockets = 0;        // taken by connect(), even a failed one; freed by stop()
  int timeoutMs = 0;          // last setConnectionTimeout()
  size_t waitAtConnect = 0;   // the board's wait for the module's answer during connect()
  std::string sent;
};
inline FakeNet net;

// The board's AT channel to the WiFi module: how long it waits for an answer.
#define MODEM_TIMEOUT 10000
struct ModemClass {
  size_t wait = MODEM_TIMEOUT;
  void timeout(size_t ms) { wait = ms; }
};
inline ModemClass modem;

class WiFiClient {
 public:
  void setConnectionTimeout(int ms) { net.timeoutMs = ms; }
  int connect(const char*, uint16_t) {
    ++net.connects;
    net.waitAtConnect = modem.wait;
    if (!hasSocket_) {  // as WiFiS3 1.6.0: getSocket() before connecting, kept when it fails
      hasSocket_ = true;
      ++net.openSockets;
    }
    pos_ = 0;
    connected_ = !net.refuse;
    return connected_ ? 1 : 0;
  }
  size_t write(const uint8_t* buf, size_t size) {
    ++net.writes;
    net.sent.append((const char*)buf, size);
    return size;
  }
  size_t print(const char* s) { return write((const uint8_t*)s, strlen(s)); }  // one modem command each
  int available() { return connected_ ? (int)(net.answer.size() - pos_) : 0; }
  int read() { return pos_ < net.answer.size() ? (unsigned char)net.answer[pos_++] : -1; }
  uint8_t connected() { return connected_ && pos_ < net.answer.size(); }
  void stop() {
    if (hasSocket_) --net.openSockets;
    hasSocket_ = false;
    connected_ = false;
  }

 private:
  bool hasSocket_ = false;
  bool connected_ = false;
  size_t pos_ = 0;
};

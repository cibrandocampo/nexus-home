// OTAUpdate stand-in: a download that completes at once with a valid image.
#pragma once

struct FakeOta {
  int begins = 0;
  int downloads = 0;
};
inline FakeOta otaCalls;

class OTAUpdate {
 public:
  enum { OTA_ERROR_NONE = 0 };
  int begin(const char*) { ++otaCalls.begins; return OTA_ERROR_NONE; }
  int startDownload(const char*, const char*) { ++otaCalls.downloads; return 1000; }
  int downloadProgress() { return 1000; }
  int verify() { return OTA_ERROR_NONE; }
  int update(const char*) { return OTA_ERROR_NONE; }
};

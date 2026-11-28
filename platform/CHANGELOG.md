# Changelog

All notable changes to the nexusHome platform. Versions follow [Semantic Versioning](https://semver.org/);
a published GitHub release `platform-vX.Y.Z` publishes the image tags `X.Y.Z` and `stable`.

## Unreleased

### Added
- Platform created from [fastapi-react-template](https://github.com/cibrandocampo/fastapi-react-template)
  `af8fea9`: sign-in with an emailed code or a password, users and roles, profile (language, colour
  scheme, time zone), one production image with PostgreSQL 19, end-to-end tests (see `TEMPLATE.md`).
- Devices (phase 2): registry by LAN scan or address with tokens encrypted at rest (a board without a
  token gets one), state polling with online/offline and restarts, event history collected from the
  boards with who sent each command, commands with an audit trail, the boards' settings, restart and
  token rotation; dashboard, device pages, history and device administration (en, es, gl).
- Garage board simulator (`simulator/`) for the dev stack, the tests and the end-to-end suite.
- Firmware (phase 3): a catalogue of GitHub releases (`garage-v<version>`, SHA256SUMS and the .ota
  header checked) and uploaded builds (a `.bin` is converted like the board tool), kept in
  `$DATA_PATH/firmware`; updates installed from the platform and followed to the end, shaped like Home
  Assistant's `update` entity (`DEVICE_BASE_URL`); catalogue and update pages (en, es, gl). Synology
  deployment guide (`docs/deployment.md`).

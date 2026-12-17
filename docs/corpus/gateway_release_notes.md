---
doc_id: GW-RELEASE
title: Telemetry Gateway - Firmware Release Notes
doc_type: reference
---

# Telemetry Gateway - Firmware Release Notes

## Version 4.2.0 (October 2026)

- Rolled out per device during maintenance windows. **Each device loses telemetry for about
  60 minutes** while its connector restarts; expect an E900/E901 pair.
- Improved buffering during short network interruptions (under 30 seconds).
- Fixed: heartbeat delay warnings (E120) logged twice.

## Version 4.1.3 (July 2026)

- Fixed timestamp drift of up to 2 seconds per day on older controllers.
- Added firmware integrity check event E110.

## Version 4.1.0 (April 2026)

- All timestamps now stored in UTC. Earlier versions stored local time; data before April 2026
  in the archive was converted during migration.

## Known issues

- A reboot of the Plant South network switch causes a telemetry gap of 1-2 hours for devices
  on that switch. The equipment itself keeps running.

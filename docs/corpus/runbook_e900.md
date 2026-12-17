---
doc_id: RB-E900
title: Runbook E900 - Communication Loss
doc_type: runbook
---

# Runbook E900 - Communication Loss

## What it means

E900 means the telemetry gateway stopped receiving data from a device. **It is a data problem,
not an equipment fault.** The equipment usually keeps running normally. E901 "Communication
restored" follows when data resumes.

## Common causes

- Planned **gateway firmware updates** (see the release notes; data gaps of about an hour are
  expected during an update).
- **Network switch reboots** in the plant network, typically 1-2 hours of missing data for all
  devices on that switch.
- Loose sensor cable or failed sensor transmitter (affects one device, may be intermittent).

## What to do

1. Check whether other devices on the same switch or site also lost data. Many devices at
   once means a network or gateway issue.
2. Check the IT change calendar and the gateway release notes for planned work.
3. If only one device is affected and data has not returned after 2 hours, send an instrument
   technician to check the transmitter and cable.

## Important for analysis

Gaps in telemetry are not zero values. When analysing trends, treat the gap as missing data;
do not interpret it as the device stopping or the readings dropping to zero.

---
doc_id: GW-OVERVIEW
title: Telemetry Gateway - System Overview
doc_type: reference
---

# Telemetry Gateway - System Overview

## Data flow

Each device controller sends readings to the plant telemetry gateway over the OT network.
The gateway timestamps each reading in **UTC**, buffers it, and writes it to the time-series
database. Device events (error codes) are forwarded the same way.

## Sampling

- One reading per minute per signal: temperature, pressure, vibration, and current.
- Vibration is reported as RMS velocity in mm/s over the last minute.
- Readings are averaged over the minute, so very short spikes are smoothed.

## Time zones

All stored timestamps are UTC. The plants operate on US Central time (UTC-6 in winter, UTC-5
in summer). When an operator says "around 10 in the morning", convert to UTC before querying.

## Data gaps

If a device or the network is unreachable, readings for that period are missing; the gateway
does not back-fill. An E900 event marks the start of the gap and E901 marks the end.

## Device naming

Devices are named by type and number: PUMP-xx (CP-200 pumps), COMP-xx (AC-500 compressors),
CHIL-xx (CH-300 chillers), CONV-xx (CM-100 conveyor drives). Odd-numbered devices are in
Plant North and even-numbered devices are in Plant South.

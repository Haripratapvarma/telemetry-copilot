---
doc_id: RB-INFO
title: Informational Events E105, E110, E120 - Reference
doc_type: runbook
---

# Informational Events E105, E110, E120 - Reference

These events are severity **info**. They are logged for traceability and need no action
unless they appear together with a warning or critical event.

## E105 - Scheduled self-test passed

The device controller ran its built-in self-test and passed. Logged at random times, about
once a day per device.

## E110 - Firmware integrity check OK

The controller verified its firmware checksum. Routine.

## E120 - Heartbeat delayed (>30 s)

The gateway received a heartbeat late. Occasional E120 events are normal on a busy network.
Many E120 events in a short time on one device can come before an E900 communication loss;
check the network cable if they cluster.

## Filtering advice

When investigating an incident, filter events to severity **warning** and above first. Include
info events only when building a full timeline.

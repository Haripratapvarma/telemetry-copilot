---
doc_id: INC-1003
title: Incident Report INC-1003 - PUMP-01 Low Discharge Pressure, June 2026
doc_type: incident_report
device_model: CP-200
device_id: PUMP-01
---

# Incident Report INC-1003 - PUMP-01 Low Discharge Pressure, June 2026

## Summary

On 2 June 2026 at 11:00 UTC, PUMP-01 (CP-200, Plant North) raised E310 low-pressure alarms.
Discharge pressure fell from 4.6 bar to about 3.4 bar within minutes and stayed low.

## Findings

- Water was spraying from the mechanical seal area.
- The seal had been in service for 26 months, past the 2-year replacement interval in the
  manual.

## Root cause

**Mechanical seal leak** due to seal face wear; the scheduled replacement had been postponed.

## Corrective actions

- Seal replaced using PROC-SEAL; pump returned to service 3 June 09:30 UTC.
- Seal replacement dates for all CP-200 pumps added to the maintenance planning system.

## Lessons learned

A large, sudden pressure drop that does not recover is the signature of a seal failure. The
standby pump should be started immediately to protect the process.

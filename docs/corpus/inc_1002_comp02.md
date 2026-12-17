---
doc_id: INC-1002
title: Incident Report INC-1002 - COMP-02 Elevated Vibration, May 2026
doc_type: incident_report
device_model: AC-500
device_id: COMP-02
---

# Incident Report INC-1002 - COMP-02 Elevated Vibration, May 2026

## Summary

After a planned motor replacement on 19 May 2026, COMP-02 (AC-500, Plant South) ran with
vibration around 5.8 mm/s at the motor end, above the 5.5 mm/s warning level. E402 warnings
were raised from 22:10 UTC. Vibration was high but **steady**; it did not keep rising.

## Investigation

- Vibration was high from the first start after maintenance, which is the typical signature of
  misalignment rather than bearing wear.
- Laser alignment check showed 0.35 mm parallel offset at the coupling.

## Root cause

**Coupling misalignment** after the motor was reinstalled without a laser alignment check.

## Corrective actions

- Coupling re-aligned on 20 May at 06:00 UTC. Vibration returned to 3.0 mm/s.
- Laser alignment made a mandatory sign-off step after any motor removal.

## Note for future investigations

Bearing wear on this compressor would look different: a gradual rise in vibration over one or
two days instead of a step change.

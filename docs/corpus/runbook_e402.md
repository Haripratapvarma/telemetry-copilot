---
doc_id: RB-E402
title: Runbook E402 - High Vibration
doc_type: runbook
---

# Runbook E402 - High Vibration

## When this fires

E402 fires when RMS vibration velocity exceeds the model's warning limit.

## Read the trend before acting

- **Gradual rise over one to three days**, still increasing: a rolling-element bearing is
  wearing out. This is the classic pattern for motor bearings and for cooling fan bearings.
  Plan a bearing replacement (PROC-BEARING) before it fails. On pumps, a fan bearing failure
  is often followed by overheating.
- **Step change within hours**, then steady: something came loose. Check mounting bolts,
  anti-vibration pads, and the coupling guard.
- **High but steady from the moment the unit restarted after maintenance**: coupling
  misalignment.

## Actions

1. Confirm the reading with a handheld vibration meter at the same measurement point.
2. If vibration exceeds the alarm limit, stop the unit and switch to standby.
3. Record findings in the work order; attach the trend screenshot.

## Why early action matters

Bearing failures that are caught during the gradual-rise phase cost a few hours of planned
work. Failures that run to destruction can damage the shaft, the fan, or the airend.

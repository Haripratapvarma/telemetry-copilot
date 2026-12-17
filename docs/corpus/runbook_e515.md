---
doc_id: RB-E515
title: Runbook E515 - Motor Overcurrent
doc_type: runbook
---

# Runbook E515 - Motor Overcurrent

## When this fires

E515 fires when motor current exceeds the warning limit. Sustained current above the alarm
limit trips the motor protection relay.

## Triage

1. Check how long the high current lasted.
   - Under an hour, square-shaped, then back to normal: a **transient mechanical load**, such as
     a conveyor belt jam or debris on rollers. Clear the obstruction and find out why it
     happened.
   - Rising over hours or days: mechanical drag (bearing, rubbing impeller, gearbox).
2. Check whether temperature rose too. A short surge raises temperature slightly; long
   overcurrent can trigger E201.
3. For conveyors, ask operators whether an oversized or skewed load was on the belt.

## Escalation

Two or more E515 events on the same conveyor in a week: review loading practices with the
shift lead, and check side-guide alignment.

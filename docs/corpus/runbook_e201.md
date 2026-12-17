---
doc_id: RB-E201
title: Runbook E201 - High Temperature
doc_type: runbook
---

# Runbook E201 - High Temperature

## When this fires

E201 is raised as a **warning** when a temperature signal crosses the model's warning limit and
escalates to **critical** at the alarm limit. It applies to all equipment models.

## First 10 minutes

1. Open the device's temperature trend for the last 24 hours. Note when the rise started and
   whether it is still climbing.
2. Compare with motor current over the same window.
   - Temperature up, current flat: **cooling problem** (fan, blocked intake, fouled condenser).
   - Temperature and current up together: **mechanical or electrical load** problem.
3. Check vibration for the previous 72 hours. A vibration rise that started a day or more
   *before* the temperature rise points to a failing fan or bearing.
4. If temperature is within 3 °C of the trip limit and still rising, reduce load or switch to
   the standby unit.

## Escalation

- Critical E201 lasting more than 30 minutes: call the on-shift maintenance technician.
- Repeat E201 on the same device within 30 days: open a reliability review and attach the
  previous incident report.

## Do not

- Do not reset the alarm repeatedly to keep the unit running.
- Do not remove the fan cover while the motor can start; follow PROC-LOTO.

## Related

Model-specific causes are in each equipment manual under "High temperature".

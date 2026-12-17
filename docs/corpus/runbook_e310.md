---
doc_id: RB-E310
title: Runbook E310 - Low Pressure
doc_type: runbook
---

# Runbook E310 - Low Pressure

## When this fires

E310 fires when discharge, refrigerant, or lubrication pressure falls below the model's
warning limit, and escalates to critical at the alarm limit.

## Triage

Look at the **shape** of the pressure trend:

| Shape | Likely cause |
|---|---|
| Sudden drop of 1 bar or more that stays down | Seal failure or large leak |
| Small drop (0.3-0.6 bar) that stays down | Partially closed valve, small leak, refrigerant loss |
| Drop that recovers by itself within an hour | Demand spike or valve operation by operators |

Then:

1. Ask operations whether any valves were operated or maintenance was done in the last
   24 hours. Valves left partly closed after maintenance are a frequent cause on pumps.
2. Walk down the unit and look for visible leakage (water at a pump seal, oil, frost spots on
   refrigerant lines).
3. For chillers, do not add refrigerant until the leak is found (PROC-LEAK).

## Escalation

Critical E310 on a pump means the process may be starved; notify the area supervisor
immediately.

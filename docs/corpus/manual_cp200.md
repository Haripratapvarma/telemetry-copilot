---
doc_id: MAN-CP200
title: CP-200 Centrifugal Pump - Operation and Maintenance Manual
doc_type: manual
device_model: CP-200
---

# CP-200 Centrifugal Pump - Operation and Maintenance Manual

## 1. Overview

The CP-200 is a single-stage end-suction centrifugal pump driven by a 7.5 kW TEFC induction
motor. It is used for process water transfer and cooling loops. The motor is cooled by a
shaft-mounted cooling fan behind a perforated fan cover; the pump bearings are grease
lubricated, and the shaft is sealed with a single mechanical seal.

## 2. Normal operating ranges

Under normal load the gateway should report values close to these:

| Signal | Normal range | Notes |
|---|---|---|
| Motor temperature | 54-62 °C | Follows plant load; peaks mid-afternoon |
| Discharge pressure | 4.4-4.8 bar | Depends on valve line-up |
| Vibration (velocity, RMS) | 1.8-2.6 mm/s | Measured at the motor drive-end bearing |
| Motor current | 16-20 A | At 460 V |

A slow daily swing of a few degrees in temperature and about 1 A in current is normal and
reflects the production schedule.

## 3. Alarm limits

| Signal | Warning | Alarm (trip) |
|---|---|---|
| Motor temperature | 70 °C | 75 °C |
| Discharge pressure | below 4.1 bar | below 3.8 bar |
| Vibration | 3.5 mm/s | 4.5 mm/s |
| Motor current | 22 A | 24 A |

## 4. Troubleshooting

### 4.1 High motor temperature (E201)

Most common causes, in order of likelihood:

1. **Cooling fan failure or damaged fan.** The fan is the only forced cooling for the motor.
   A failing fan bearing usually shows up first as a *slow rise in vibration over one to
   three days*, followed by a rapid temperature climb when the fan seizes or loses blades.
2. **Blocked fan cover intake.** Dust, rags, or plastic sheeting over the fan cover restrict
   airflow. Temperature rises gradually during high-load shifts.
3. **Low lubricant level in the bearings.** Friction heat raises motor temperature by several
   degrees, often at night when the area is cooler and nobody is checking.
4. **Overload.** Running far right on the pump curve raises current and temperature together.

If temperature rises *without* a matching rise in current, suspect cooling (fan, cover) rather
than electrical overload.

### 4.2 Low discharge pressure (E310)

- **Mechanical seal leak:** visible water at the seal gland; pressure drops by 1 bar or more
  and stays low until the seal is replaced. See procedure PROC-SEAL.
- **Partially closed suction valve:** common after maintenance. Pressure drops by a few tenths
  of a bar; no leak is visible. Check valve positions against the line-up sheet.
- **Air in the suction line** or a worn impeller cause smaller, unstable drops.

### 4.3 High vibration (E402)

Check, in order: cooling fan (bearing wear, imbalance), motor and pump bearings, coupling
alignment, and loose baseplate bolts. A vibration rise that comes before a temperature alarm
points strongly to the cooling fan.

### 4.4 High motor current (E515)

Check for impeller rubbing, a seized pump bearing, or running at excessive flow. Current that
rises together with temperature over hours suggests a mechanical drag.

## 5. Preventive maintenance

| Interval | Task |
|---|---|
| Weekly | Inspect fan cover for blockage; check for seal leakage |
| Monthly | Check bearing lubricant level; record vibration |
| Every 6 months | Re-grease bearings; inspect cooling fan blades and fan bearing |
| Every 2 years | Replace mechanical seal; replace cooling fan bearing |

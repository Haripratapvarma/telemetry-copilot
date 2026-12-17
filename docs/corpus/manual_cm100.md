---
doc_id: MAN-CM100
title: CM-100 Conveyor Drive Motor - Operation and Maintenance Manual
doc_type: manual
device_model: CM-100
---

# CM-100 Conveyor Drive Motor - Operation and Maintenance Manual

## 1. Overview

The CM-100 is a 5.5 kW gear motor driving a flat-belt conveyor. It includes a helical gearbox
with a pressurized lubrication circuit. The gateway reports motor temperature, gearbox
lubrication pressure, gearbox vibration, and motor current.

## 2. Normal operating ranges

| Signal | Normal range | Notes |
|---|---|---|
| Motor temperature | 42-48 °C | |
| Gearbox lubrication pressure | 5.9-6.1 bar | Very stable in normal operation |
| Vibration (velocity, RMS) | 2.3-3.3 mm/s | Varies with conveyor load |
| Motor current | 10-14 A | Rises with belt load |

## 3. Alarm limits

| Signal | Warning | Alarm (trip) |
|---|---|---|
| Motor temperature | 55 °C | 60 °C |
| Lubrication pressure | below 5.7 bar | below 5.5 bar |
| Vibration | 4.2 mm/s | 5.0 mm/s |
| Motor current | 15 A | 16 A |

## 4. Troubleshooting

### 4.1 Motor overcurrent (E515)

Current on a conveyor drive tracks the mechanical load on the belt.

- **Belt jam:** a sudden, square-shaped current step of 4-6 A that lasts until the jam is
  cleared, typically 20-60 minutes. The most frequent cause is **misaligned or oversized load**
  wedging against the side guides. Temperature rises a little during the event.
- **Debris on rollers:** shorter, smaller surges (around 4 A for under 30 minutes) when
  packaging scraps build up under the return rollers.
- Gearbox damage: current rises slowly over days.

If current returns to normal as soon as the belt is cleared, no repair is needed beyond
clearing the cause; record the event.

### 4.2 High motor temperature (E201)

Usually a consequence of repeated overcurrent events or a blocked motor fan.

### 4.3 Low lubrication pressure (E310)

Low oil level in the gearbox or a clogged oil filter.

### 4.4 High vibration (E402)

Belt tracking problems, worn roller bearings, or gear tooth damage.

## 5. Preventive maintenance

| Interval | Task |
|---|---|
| Daily | Clear debris from under the return rollers |
| Weekly | Check belt tracking and side guides |
| Every 3 months | Change gearbox oil filter |
| Yearly | Gearbox oil change; inspect rollers |

---
doc_id: MAN-AC500
title: AC-500 Rotary Screw Air Compressor - Operation and Maintenance Manual
doc_type: manual
device_model: AC-500
---

# AC-500 Rotary Screw Air Compressor - Operation and Maintenance Manual

## 1. Overview

The AC-500 is an oil-injected rotary screw compressor supplying plant instrument and tool air.
A 30 kW motor drives the airend through a flexible coupling. Intake air passes through a dry
paper filter; heat is removed by an air-cooled oil cooler.

## 2. Normal operating ranges

| Signal | Normal range | Notes |
|---|---|---|
| Discharge temperature | 74-82 °C | Higher in summer and at peak demand |
| Discharge pressure | 7.9-8.5 bar | Load/unload band 7.8-8.6 bar |
| Vibration (velocity, RMS) | 2.6-3.6 mm/s | Measured at the motor bearing housing |
| Motor current | 39-45 A | |

## 3. Alarm limits

| Signal | Warning | Alarm (trip) |
|---|---|---|
| Discharge temperature | 90 °C | 95 °C |
| Discharge pressure | below 7.4 bar | below 7.0 bar |
| Vibration | 5.5 mm/s | 7.1 mm/s |
| Motor current | 49 A | 52 A |

## 4. Troubleshooting

### 4.1 High discharge temperature (E201)

1. **Clogged intake air filter.** The most common cause. A restricted filter raises the
   compression ratio, so temperature climbs by 10-20 °C over a few hours, usually during the
   afternoon peak. Check the filter differential-pressure indicator and replace the element.
2. **Dirty oil cooler fins** reduce heat rejection; temperature rises slowly over weeks.
3. **Low oil level** or a stuck thermostatic valve.

### 4.2 Low discharge pressure (E310)

Excess air demand, a leak in the distribution header, or a failed inlet valve. Compare with the
plant air flow meter before opening the compressor.

### 4.3 High vibration (E402)

- **Motor or airend bearing wear:** vibration rises *gradually over one or two days* and keeps
  rising until the bearing is replaced. Do not wait for the trip limit; schedule replacement
  when vibration exceeds 5 mm/s. See PROC-BEARING.
- **Coupling misalignment:** vibration is high but steady, often after maintenance work on the
  motor. Re-align the coupling with a laser alignment tool.
- Loose mounting feet or a cracked anti-vibration pad.

### 4.4 High motor current (E515)

Running continuously loaded at high pressure, a failing minimum-pressure valve, or low supply
voltage.

## 5. Preventive maintenance

| Interval | Task |
|---|---|
| 500 h | Inspect intake filter; replace if indicator is in the red |
| 2000 h | Replace intake filter and oil filter; clean oil cooler |
| 4000 h | Change compressor oil; check coupling alignment |
| 16000 h | Replace motor bearings |

---
doc_id: MAN-CH300
title: CH-300 Water-Cooled Chiller - Operation and Maintenance Manual
doc_type: manual
device_model: CH-300
---

# CH-300 Water-Cooled Chiller - Operation and Maintenance Manual

## 1. Overview

The CH-300 is a 300 kW scroll-compressor chiller supplying chilled water to process equipment.
It uses R-410A refrigerant. The gateway reports condenser leaving-water temperature, refrigerant
discharge pressure, compressor vibration, and compressor motor current.

## 2. Normal operating ranges

| Signal | Normal range | Notes |
|---|---|---|
| Condenser water temperature | 32-40 °C | Swings with cooling load and outside temperature |
| Refrigerant pressure | 12.0-13.0 bar | |
| Vibration (velocity, RMS) | 1.2-1.6 mm/s | Scroll compressors run very smoothly |
| Compressor current | 51-59 A | |

## 3. Alarm limits

| Signal | Warning | Alarm (trip) |
|---|---|---|
| Condenser water temperature | 42 °C | 45 °C |
| Refrigerant pressure | below 11.9 bar | below 11.5 bar |
| Vibration | 2.2 mm/s | 2.8 mm/s |
| Compressor current | 64 A | 68 A |

## 4. Troubleshooting

### 4.1 High condenser temperature (E201)

1. **Fouled condenser coil or tubes.** Scale and debris reduce heat transfer. Temperature
   climbs a few degrees above normal during the afternoon load peak and recovers at night.
   Clean the coil (see PROC-COIL).
2. Low condenser water flow: check strainers and the condenser pump.
3. Non-condensable gas in the refrigerant circuit.

### 4.2 Low refrigerant pressure (E310)

A **refrigerant leak** is the most likely cause. Pressure falls by a few tenths of a bar and
stays low; capacity drops. Typical leak points are service valve caps, Schrader cores and
brazed joints. Perform a leak check (PROC-LEAK) before topping up. Never top up without
finding the leak.

### 4.3 High vibration (E402)

Because normal vibration is so low, even a small increase matters. **Loose compressor mounting
bolts** or worn rubber grommets cause vibration to roughly double within hours. Re-torque
mounting bolts to 35 N·m. Persistent high vibration after re-torque indicates internal scroll
damage.

### 4.4 High compressor current (E515)

High head pressure from a fouled condenser, or low supply voltage.

## 5. Preventive maintenance

| Interval | Task |
|---|---|
| Monthly | Inspect condenser coil; check strainers |
| Quarterly | Leak check at service valves; re-torque compressor mounts |
| Yearly | Chemical cleaning of condenser; oil analysis |

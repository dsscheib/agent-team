---
name: kicad-bringup-plan
description: >-
  Staged hardware power-up and fault-isolation procedure from unpowered resistance
  checks through current-limited rail bring-up and live bus testing. Use when
  writing or reviewing PCB bring-up plans or prototype test steps.
---

# KiCad Hardware Bring-up Planning

## Steps
1. Require a verified schematic/pin-map and completed visual solder inspection before any power is applied.
2. Structure bring-up in gated stages with explicit pass/fail criteria and current limits:
   - Unpowered continuity & rail-to-GND resistance checks.
   - Current-limited power-only bring-up checking rail levels, ripple, and absence of overshoot.
   - USB enumeration, debug/serial console, and committed-firmware flashing checks.
   - Bus emulation / current-limited interface check (listen-only before active TX).
   - Live target hookup only with safety interlocks and human observation.
3. Map every rail and key signal to its test point (`TP*`) and specify safe ground-reference checks (DMM to earth before connecting grounded oscilloscopes or USB hosts).
4. Gate every higher-energy or powered step behind explicit human approval; never assume hardware was tested without supplied bench evidence.

## Verification
- Cross-check all referenced net names, test points, resistors, and nominal voltages against the current schematic files and `docs/electronics/design-requirements.md`.

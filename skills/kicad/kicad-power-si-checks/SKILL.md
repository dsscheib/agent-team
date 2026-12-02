---
name: kicad-power-si-checks
description: >-
  Deep check for switching converter hot loops, decoupling placement, transient/ESD
  protection, rail dissipation, reference planes, and return paths. Use when
  reviewing power stages, off-board bus interfaces, or critical PCB routing.
---

# KiCad Power & Signal-Integrity Checks

## Steps
1. Verify off-board interfaces and power inputs for series surge/fault limiting, clamping voltages vs. downstream semiconductor maximums (`V_DSS`, `V_RRM`, `VDD + 0.3 V`), unpowered back-feed paths, and cold/hot temperature drift.
2. Inspect switching converter hot loops, inductor saturation margin, inrush current, thermal dissipation in small packages, and fail-safe pull-up/pull-down states at MCU reset.
3. Run `python3 tools/kicad/layout_metrics.py` with `--net`, `--pair`, `--decoupling`, and `--loop` flags on critical nets/ICs to quantify track length, vias, reference-plane coverage, skew, and loop areas.
4. Separate first-order hand estimates from full EM/SPICE simulation or oscilloscope measurement, and log open measurements explicitly.

## Verification
- Document exact component ratings with datasheet citations, worst-case calculations, and remaining bench measurements before sign-off.

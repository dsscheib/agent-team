---
name: kicad-dfm-oshpark
description: >-
  PCB fabrication and DFM checklist for OSH Park 2-layer rules, hand-assembly
  constraints, soldermask/silkscreen overrides, and staging Gerbers. Use before
  finalizing PCB layout, reviewing DRC waivers, or staging manufacturing files.
---

# KiCad DFM & Fabrication Readiness

## Steps
1. Check `docs/electronics/design-requirements.md` and `garage-door-control.kicad_pro` / project `.kicad_pro` rules against the target fabricator limits (e.g., OSH Park 2-layer: track/clearance, annular ring, drill/via size, copper-to-edge, slot width, silkscreen line width, soldermask expansion/web).
2. Run layout metrics (`python3 tools/kicad/layout_metrics.py <board.kicad_pcb>`) and ERC/DRC with parity (`python3 tools/kicad/verify.py --project hardware`).
3. Verify every DRC `lib_footprint_mismatch` or override warning matches documented waivers (e.g., `allow_soldermask_bridges` or trimmed silkscreen in `hardware/README.md`) and watch out for hand-assembly risks (fine-pitch QFN/USB-C mask bridges, central thermal pads, custom footprint 1:1 paste).
4. Walk `docs/electronics/release-checklist.md`; stage Gerbers/drills only via `tools/kicad/fabrication_export.py` into `reports/fab-staging/` when explicitly requested. Never upload or place fabrication orders.

## Verification
- Report exact ERC/DRC counts (distinguishing waived vs. unwaived warnings), board dimensions/layers/vias, unfilled zone count, and any unmeasured DFM rules.

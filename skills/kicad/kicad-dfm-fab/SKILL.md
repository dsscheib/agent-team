---
name: kicad-dfm-fab
description: >-
  PCB fabrication, DFM, and assembly readiness checklist covering fabricator rule
  verification, DRC waivers, soldermask/silkscreen/paste checks, and staging Gerbers.
  Use before finalizing PCB layout, reviewing DRC waivers, or staging fab outputs.
---

# KiCad DFM & Fabrication Readiness

## Steps
1. Check `docs/electronics/design-requirements.md` and the project `.kicad_pro` / `.kicad_pcb` rules against the target fabricator's capabilities (e.g., OSH Park 2-layer or JLCPCB/PCBWay multilayer limits: track/clearance, annular ring, drill/via size, copper-to-edge, slot width, silkscreen line width, soldermask expansion/web).
2. Run layout metrics (`python3 tools/kicad/layout_metrics.py <board.kicad_pcb>`) and ERC/DRC with schematic parity (`python3 tools/kicad/verify.py --project . --require-complete`, or pass the board directory).
3. Verify every DRC `lib_footprint_mismatch` or rule override matches documented project waivers (in `docs/electronics/` or the project README) and inspect assembly risks (fine-pitch QFN/USB-C soldermask bridges, exposed thermal pads, custom footprint paste apertures, fiducials, and polarity marks).
4. Walk `docs/electronics/release-checklist.md`; stage Gerbers and drills only via `tools/kicad/fabrication_export.py` into `reports/fab-staging/` when explicitly requested. Never upload or place fabrication orders.

## Verification
- Report exact ERC/DRC counts (distinguishing waived vs. unwaived warnings), board dimensions/layers/vias, unfilled zone count, and any unmeasured DFM rules.

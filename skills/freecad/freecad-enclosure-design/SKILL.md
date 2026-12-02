---
name: freecad-enclosure-design
description: >-
  Workflow for parametric PCB enclosures in FreeCAD using measured PCB envelopes,
  mounting bosses, heat-set inserts, connector openings, ventilation, and clearances.
  Use when designing or reviewing electronic housings in FreeCAD.
---

# FreeCAD Enclosure Design

## Steps
1. Start from measured PCB dimensions, mounting-hole coordinates, keepouts, tall component heights, and connector positions (ideally an exported KiCad STEP model or verified drawing—never guess dimensions).
2. Parameterize wall thickness, PCB/edge clearances, fastener hole diameters, boss heights, heat-set insert specs, and lid lip tolerances in named spreadsheet/sketch parameters or reproducible Python scripts under `scripts/`.
3. Check connector plug clearance, antenna keepout (no metal/thick walls detuning RF traces if applicable), fastener tool access, and thermal/ventilation airflow.
4. Avoid fragile topological naming references in PartDesign features; recompute and save native `.FCStd` files.

## Verification
- Run `flatpak run --command=FreeCADCmd org.freecad.FreeCAD tools/freecad/inspect_model.py` (or local `FreeCADCmd`) to verify valid solids, non-zero volume, and bounding envelope against PCB clearances.

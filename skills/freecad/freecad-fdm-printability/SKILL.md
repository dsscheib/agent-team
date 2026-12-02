---
name: freecad-fdm-printability
description: >-
  FDM 3D-printing and OrcaSlicer checklist covering print orientation, anisotropic
  strength, overhangs, bridges, wall/nozzle limits, tolerance coupons, and STL/3MF
  export. Use when evaluating CAD printability or preparing slicer exports.
---

# FreeCAD FDM Printability & Slicing

## Steps
1. Check `AGENTS.md` and `docs/mechanical/design-requirements.md` / `docs/mechanical/slicing.md` for the owner's selected printer, nozzle size, filament material, and build volume.
2. Evaluate part orientation for load paths (avoid tension across layer lines on snap clips/bosses), minimal supports, overhang angles, and bridge spans.
3. Verify minimum wall thickness against perimeter line widths, horizontal hole/slot clearance (do not treat example clearances as calibrated printer tolerances without a test coupon), and heat-distortion margins.
4. Check printer fit with `python3 tools/freecad/check_build_volume.py <report.json> --volume X Y Z` and export STL/3MF only into `exports/`. Never generate G-code unless explicitly asked, and never upload or start a print.

## Verification
- Confirm valid manifold solids via `tools/freecad/inspect_model.py`, verify build-volume exit status `0`, and report any uncalibrated tolerances requiring a physical test coupon.

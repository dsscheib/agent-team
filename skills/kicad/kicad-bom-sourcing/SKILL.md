---
name: kicad-bom-sourcing
description: >-
  Workflow for MPN validation, KiCad symbol/footprint sourcing order, datasheet
  verification, and Digi-Key/Mouser/Feeder availability checks. Use when selecting
  electronic parts, validating footprints against datasheets, or checking BOM stock/lifecycle.
---

# KiCad BOM & Component Sourcing

## Steps
1. Look up parts strictly by exact Manufacturer Part Number (MPN) including package suffix, never by distributor catalog code alone.
2. Search for symbols, footprints, and 3D models in order: (a) project-local symbol and footprint libraries, (b) KiCad 10 standard libraries, (c) Digi-Key product ECAD / Ultra Librarian library, (d) Mouser ECAD models, (e) SnapMagic/Octopart, (f) manufacturer site. Treat any model as unverified until pin numbers, electrical types, and pad dimensions match the datasheet.
3. Verify Active lifecycle status and stock at approved distributors (e.g., Digi-Key or Mouser) with:
   - Candidate search: `python3 tools/kicad/check_availability.py --search "keywords" --in-stock --active`
   - BOM check: `python3 tools/kicad/check_availability.py --bom <bom.csv> --boards <N>` (use `--boards 1` when a CSV already lists total order quantities rather than per-board quantities; note on-hand Feeder inventory if configured).
4. Record distributor, supplier P/N, stock, and check date; propose compatible alternates without silently substituting. Never print/commit API credentials or place orders.

## Verification
- Confirm BOM CSVs are freshly exported from the current schematic and retain `reports/kicad/availability-*.csv` outputs for human ordering review.

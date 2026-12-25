# Expected results of the example (last verified run, 2026-12-01)

The numbers below come from the last complete rebuild in Capture 17.2-2016 and Allegro 17.2.

## Generation (gen_dsn.py)

| Item | Expected |
|---|---|
| custom library symbols (phase A) | 12 |
| parts placed (phase B) | 78 |
| BOM properties written (phase B) | 218 |
| wires per page (phase C) | POWER 56, MCU 154, IO 46 (256 in total) |
| net aliases per page | POWER 19, MCU 56, IO 0 (75 in total) |
| phase D, per page | `bad=0`, `onpage` at least the wire count above (PlaceWire splits a wire where it passes a pin, so the decoupling rails add segments: the 2026-12-01 rebuild read POWER 78/56, MCU 166/154, IO 46/46), final `saved` |

These counts are also asserted offline: `tests/run_offline.py` regenerates all Tcl of phases A to D from `spec.py` and
compares it with the recorded run.

## pstswp (check_nl.py)

- `nets expected=58 got=58 mismatches=0`
- `parts=78/78`
- `log_err_warn=0`

## netrev (netrev.py)

- `NETREV 0/0/0`: No error, No oversight, No warning detected (needs every footprint name on your `psm_path`).

## BOM (bom.py)

- `parts read=78  groups=39  jlc lines populated parts=68  mismatches=0`
- `bom_<run>.csv`: 39 lines; `bom_<run>_jlc.csv`: 34 lines of populated parts with an LCSC number (68 parts), DNP and bare test pads left out.

## PDF (Capture 25.1, prepare_pdf.py --check)

- 3 pages, vector, MediaBox 3370 x 2384 pt (A0 landscape), about 1.7 MB.

## Footprints (build_fp.py, check_fp.py)

- 4 footprints, pins 49 / 11 / 2 / 3, every pin position and pad size equal to the builder, `DRC error objects ... 0`, `ALL OK`.

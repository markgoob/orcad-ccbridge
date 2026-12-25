# Example: ESP32-PICO-D4 + TPS61201 buck-boost (VIN 1.0 to 5.0 V -> 3V3)

A complete three-page A0 design used to verify the pipeline end to end: 78 parts, 58 nets (counting the `NC` net of
pstswp), 12 custom symbols, USB Type-C programming (CH340C + auto-program), power path, RF chain, two GPIO headers.

| File | Purpose |
|---|---|
| `spec.py` | the single source of truth: symbols, parts, connections, frames, notes, BOM table with LCSC numbers |
| `footprints.py` | Allegro 17.2 builders for the four footprints derived from vendor datasheets (QFN-48, VSON-10, chip antenna, U.FL) |
| `EXPECTED.md` | the acceptance numbers a correct run must reproduce |

Run it with the commands of `SKILL.md` section 5, using `--spec examples/esp32_pico_dcdc/spec.py`.

## Footprints: map the names to your own library

`spec.py` keeps footprint NAMES as plain strings, for example `r0603`, `c0402`, `header_2x10_p2p54_dip_180m`,
`usb-24_dx07s024jj2`, `sot23-3_h1p12_p0p95`.  These are the names the example was made with; map them to footprints
in your own library.  No footprint files for these names (no `.dra`, `.psm`, `.pad`, no geometry) are part of this
package.

Before a live run, do one of:

- rename the strings in `spec.py` (the `FP` table and the `fp=` fields of `LIBPARTS`) to footprints that exist in your library, or
- create footprints with those names in your library.

The four datasheet footprints that a standard library usually lacks (`qfn-48_h0p94_p0p50_ep`, `vson-10_h1p00_p0p50_ep`,
`ant_3p20x1p60xh1p30_smd_2p`, `ufl_2p60x3p00xh1p25_smd_3p`) can be built with
`scripts/build_fp.py --builders examples/esp32_pico_dcdc/footprints.py`.  `l0402` and `tp_1p00_smd` (also named in the
spec) are not built here; supply your own.  `netrev` (SKILL.md step 6) only comes out clean when every footprint name is
found on the `psm_path` / `pad_path` of your config.

Also check the polarity of the built-in diode, LED and MOSFET symbols against the pad numbering of the footprints you map to.

## BOM data

The LCSC part numbers, manufacturer part numbers and stock in `spec.py` were looked up on 2026-12-01.  Numbers go
stale: re-check each line before ordering.

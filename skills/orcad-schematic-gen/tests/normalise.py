"""Narrow normaliser for the golden comparison.

Only absolute paths of the run are replaced by placeholders -- nothing else is touched:
  <DESIGN_DIR>      the run's design folder, forward slashes        (e.g. in {...}/NAME.DSN)
  <DESIGN_DIR_UBS>  the same folder as phase D compares it: backslashes, upper case
  <RUN_DIR>         the run folder (pins.txt dump path)
  <CAPTURE_LIB>     the Capture 17.2 library folder (Discrete.olb, Connector.olb, capsym.olb)
The run name only occurs inside those paths, so it is normalised with them.
"""


def normalise(text, design_dir, run_dir, capture_lib):
    ubs = design_dir.replace("/", "\\").upper()
    for real, ph in ((ubs, "<DESIGN_DIR_UBS>"), (design_dir, "<DESIGN_DIR>"), (run_dir, "<RUN_DIR>"),
                     (capture_lib, "<CAPTURE_LIB>")):
        text = text.replace(real, ph)
    return text

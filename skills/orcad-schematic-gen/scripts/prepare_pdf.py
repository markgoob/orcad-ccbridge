"""Prepare (and afterwards check) the Capture 25.1 PDF export of a generated design.

  python prepare_pdf.py --spec <spec.py> --run r1 [--out <out_root>] [--config <config.toml>]
      copies <run>/design/<DESIGN>.DSN + .OLB into <run>/pdf/ (the 25.1 reads a COPY; the 17.2 design is never
      opened by 25.1) and writes <run>/pdf/export.tcl from export_pdf_25.tcl.  Prints the 25.1 launch path and the
      line to type into the 25.1 Command Window.  An earlier PDF and export_log.txt of this run are deleted, so a
      --check before the new export has run fails instead of reporting the old file.
  python prepare_pdf.py ... --check
      reads <run>/pdf/export_log.txt and the PDF; exit 0 only for a fresh, non-empty file that starts with %PDF-
      and has %%EOF in its last 1024 bytes (a cut-off file does not); with PyMuPDF installed it must also open
      without repair and have one page per spec page.
Opening 25.1 and answering its start-up dialogs is manual / computer-use work: see SKILL.md section 7.
"""
import argparse
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import skillcfg  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    skillcfg.add_common_args(ap)
    ap.add_argument("--check", action="store_true", help="verify the exported PDF instead of preparing")
    a = ap.parse_args(argv)
    cfg, paths, S = skillcfg.resolve(a)
    pdf_dir = paths.pdf
    name = "%s_%s.pdf" % (S.DESIGN, a.run)
    pdf = pdf_dir + "/" + name
    log = pdf_dir + "/export_log.txt"
    if a.check:
        if not os.path.isfile(log):
            print("no export log: the script was not run")
            return 1
        txt = open(log, encoding="utf-8", errors="replace").read()
        print(txt.strip())
        ok = os.path.isfile(pdf) and os.path.getsize(pdf) > 0 and open(pdf, "rb").read(5) == b"%PDF-" and "pdf_ok=1" in txt
        if ok:
            with open(pdf, "rb") as f:
                f.seek(max(0, os.path.getsize(pdf) - 1024))
                if b"%%EOF" not in f.read():
                    print("no %%EOF at the end of the PDF: the file is cut off")
                    ok = False
        if ok:
            try:
                import pymupdf  # optional (PyMuPDF)
            except ImportError:
                pymupdf = None
            if pymupdf is not None:
                try:            # a damaged file can still start with %PDF- and end with %%EOF
                    d = pymupdf.open(pdf)
                    print("pages=%d first page %.0f x %.0f pt" % (len(d), d[0].rect.width, d[0].rect.height))
                    if d.is_repaired:
                        print("PyMuPDF had to repair the PDF: the file is damaged")
                        ok = False
                    elif len(d) != len(S.PAGES):
                        print("the PDF has %d page(s), the spec %d" % (len(d), len(S.PAGES)))
                        ok = False
                    d.close()
                except Exception as e:
                    print("PyMuPDF cannot open the PDF: %s" % e)
                    ok = False
        print("PDF OK: " + pdf if ok else "PDF NOT OK")
        return 0 if ok else 1
    os.makedirs(pdf_dir, exist_ok=True)
    for old in (pdf, log):          # a result from an earlier export must not pass --check for this one
        if os.path.exists(old):
            os.remove(old)
            print("removed earlier result:", old)
    for ext in (".DSN", ".OLB"):
        src = paths.design + "/" + S.DESIGN + ext
        if not os.path.isfile(src):
            raise SystemExit("missing " + src)
        shutil.copyfile(src, pdf_dir + "/" + S.DESIGN + ext)
    tpl = open(HERE + "/export_pdf_25.tcl", encoding="ascii").read()
    tcl = (tpl.replace("@DSN@", pdf_dir + "/" + S.DESIGN + ".DSN").replace("@OUTDIR@", pdf_dir)
              .replace("@PDFNAME@", name).replace("@LOG@", log))
    with open(pdf_dir + "/export.tcl", "w", encoding="ascii", newline="\n") as f:
        f.write(tcl)
    print("prepared:", pdf_dir)
    print("1. close every Capture, then start 25.1 WITHOUT arguments:", cfg.capture251)
    print("2. answer the start-up dialogs (SKILL.md section 7), wait for the Capture> prompt")
    print("3. in the Command Window type:")
    print("   source {%s/export.tcl}" % pdf_dir)
    print("4. afterwards: python prepare_pdf.py --spec ... --run %s --check" % a.run)
    return 0


if __name__ == "__main__":
    sys.exit(main())

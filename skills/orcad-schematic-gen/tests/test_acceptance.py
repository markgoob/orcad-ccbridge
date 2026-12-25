"""Offline tests for the acceptance checks: each one must REPORT a failure, not only pass a good result.

check_fp (paste, per-axis mask, alphanumeric pins), build_fp (log / exit code), prepare_pdf (stale result),
export_pdf_25.tcl (XMATIC_DSN2PDF return code), check_nl (extra parts), gen_dsn (phase A / C results, re-run
guards), restart_capture (dialogs of other programs, an install path that
is a pattern), skillcfg (a named config file that does not exist).
"""
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SKILL, "scripts"))
sys.path.insert(0, HERE)

import build_fp  # noqa: E402
import check_fp  # noqa: E402
import check_nl  # noqa: E402
import gen_dsn  # noqa: E402
import prepare_pdf  # noqa: E402
import restart_capture  # noqa: E402
import skillcfg  # noqa: E402

EXAMPLE = os.path.join(SKILL, "examples", "esp32_pico_dcdc", "spec.py")
PINS = os.path.join(HERE, "fixtures", "pins.txt")


def make_pdf(pages):
    """A well-formed PDF with this many pages (PyMuPDF when installed; otherwise a hand-written one page file, for
    which only the header / %%EOF checks apply)."""
    try:
        import pymupdf
    except ImportError:
        return MINI_PDF
    d = pymupdf.open()
    for _ in range(pages):
        d.new_page()
    b = d.tobytes()
    d.close()
    return b


def have_pymupdf():
    try:
        import pymupdf  # noqa: F401
        return True
    except ImportError:
        return False


MINI_PDF = (b"%PDF-1.1\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
            b"3 0 obj<</Type/Page/MediaBox[0 0 612 792]/Parent 2 0 R>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")


def builders(*bodies):
    """A builder module made of (name, [lines]) pairs."""
    mod = types.ModuleType("fake_builders")
    mod.BUILDERS = [(lambda b=b: b) for b in bodies]
    return mod


def box(cx, cy, w, h):
    return "((%g %g) (%g %g))" % (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def dump_pin(num, x, y, cu, sm, pm):
    """One pin record in the fpdump2.il format; cu / sm / pm are (w, h) centred on the pad."""
    return 'pin "%s" xy=(%g %g) ps="P" cu=%s sm=%s pm=%s\n' % (num, x, y, box(0, 0, *cu), box(0, 0, *sm), box(0, 0, *pm))


def dump(name, pins, extra=""):
    return '==== "%s" units="millimeters"\n' % name + "".join(pins) + extra


class CheckFpTest(unittest.TestCase):
    RECT = ("fp", ['fpPadEx("PX" 2.0 1.0 2.2 1.4 1.8 0.8)', 'fpPin("PX" 0.0 0.0 "1" 0.0)'])

    def run_compare(self, mod, txt):
        return check_fp.compare(check_fp.builder_spec(mod), txt)

    def test_good_rectangular_pad_with_different_mask_expansions_passes(self):
        # mask +0.2 horizontally, +0.4 vertically: used to fail because only the x expansion was recorded
        self.assertTrue(self.run_compare(builders(self.RECT), dump("fp", [dump_pin("1", 0, 0, (2.0, 1.0), (2.2, 1.4), (1.8, 0.8))])))

    def test_wrong_paste_fails(self):
        self.assertFalse(self.run_compare(builders(self.RECT), dump("fp", [dump_pin("1", 0, 0, (2.0, 1.0), (2.2, 1.4), (2.0, 1.0))])))

    def test_wrong_mask_on_one_axis_fails(self):
        self.assertFalse(self.run_compare(builders(self.RECT), dump("fp", [dump_pin("1", 0, 0, (2.0, 1.0), (2.2, 1.2), (1.8, 0.8))])))

    def test_rotated_pin_accepts_swapped_boxes(self):
        mod = builders(("fp", ['fpPadEx("PX" 2.0 1.0 2.2 1.4 1.8 0.8)', 'fpPin("PX" 0.0 0.0 "1" 90.0)']))
        self.assertTrue(self.run_compare(mod, dump("fp", [dump_pin("1", 0, 0, (1.0, 2.0), (1.4, 2.2), (0.8, 1.8))])))
        self.assertTrue(self.run_compare(mod, dump("fp", [dump_pin("1", 0, 0, (2.0, 1.0), (2.2, 1.4), (1.8, 0.8))])))

    def test_fppad_default_mask_and_paste(self):
        mod = builders(("fp", ['fpPad("P" 0.68 0.25)', 'fpPin("P" -3.365 0.75 "5" 0.0)']))
        good = dump_pin("5", -3.365, 0.75, (0.68, 0.25), (0.78, 0.35), (0.68, 0.25))
        self.assertTrue(self.run_compare(mod, dump("fp", [good])))
        bad = dump_pin("5", -3.365, 0.75, (0.68, 0.25), (0.78, 0.35), (0.60, 0.25))
        self.assertFalse(self.run_compare(mod, dump("fp", [bad])))

    def test_alphanumeric_pins_are_compared(self):
        mod = builders(("usb", ['fpPad("P" 0.3 1.0)', 'fpPin("P" -1.0 0.0 "A1" 0.0)', 'fpPin("P" 1.0 0.0 "B12" 0.0)']))
        good = [dump_pin("A1", -1.0, 0, (0.3, 1.0), (0.4, 1.1), (0.3, 1.0)), dump_pin("B12", 1.0, 0, (0.3, 1.0), (0.4, 1.1), (0.3, 1.0))]
        self.assertTrue(self.run_compare(mod, dump("usb", good)))
        moved = [good[0], dump_pin("B12", 1.5, 0, (0.3, 1.0), (0.4, 1.1), (0.3, 1.0))]
        self.assertFalse(self.run_compare(mod, dump("usb", moved)))
        self.assertFalse(self.run_compare(mod, dump("usb", good[:1])))         # B12 missing

    def test_builder_without_pins_fails(self):
        self.assertFalse(self.run_compare(builders(("empty", ['fpPad("P" 1 1)'])), dump("empty", [])))

    def test_unparseable_or_undefined_pin_is_an_error(self):
        with self.assertRaises(SystemExit):
            check_fp.builder_spec(builders(("fp", ['fpPin("NOPAD" 0 0 "1" 0.0)'])))
        with self.assertRaises(SystemExit):
            check_fp.builder_spec(builders(("fp", ['fpPad("P" 1 1)', 'fpPin("P" 0 0 1 0.0)'])))

    def test_drc_object_fails(self):
        txt = dump("fp", [dump_pin("1", 0, 0, (2.0, 1.0), (2.2, 1.4), (1.8, 0.8))],
                   'obj drc layer="DRC ERROR CLASS/TOP" bb=((0 0) (1 1)) \n')
        self.assertFalse(self.run_compare(builders(self.RECT), txt))


class BuildFpJudgeTest(unittest.TestCase):
    GOOD = ("pad P 0.68 x 0.25 -> t\n"
            'finish fp save="fp" compile="D:/x/fp.psm"\n')
    BOTH = {".dra": True, ".psm": True}

    def test_good_build(self):
        self.assertEqual(build_fp.judge_build("fp", 0, self.GOOD, self.BOTH), [])

    def test_failures_are_reported(self):
        cases = {
            "rc": (3, self.GOOD, self.BOTH),
            "logged FAIL": (0, "LINE FAIL SILKSCREEN_TOP\n" + self.GOOD, self.BOTH),
            "pad -> nil": (0, "pad P 1 x 1 -> nil\n" + self.GOOD, self.BOTH),
            "no finish": (0, "pad P 0.68 x 0.25 -> t\n", self.BOTH),
            "compile nil": (0, 'finish fp save="fp" compile=nil\n', self.BOTH),
            "no log": (0, None, self.BOTH),
            "no psm": (0, self.GOOD, {".dra": True, ".psm": False}),
        }
        for label, (rc, log, files) in cases.items():
            self.assertTrue(build_fp.judge_build("fp", rc, log, files), label)

    def test_unknown_name_is_an_error(self):
        tmp = tempfile.mkdtemp(prefix="osg_bfp_")
        try:
            mod_path = os.path.join(tmp, "b.py")
            with open(mod_path, "w") as f:
                f.write("SOURCES = {'fp': 'x'}\nBUILDERS = [lambda: ('fp', [])]\n")
            cfgf = os.path.join(tmp, "c.toml")
            open(cfgf, "w").close()
            with self.assertRaises(SystemExit) as cm:
                build_fp.main(["--builders", mod_path, "--out", tmp, "--config", cfgf, "fp_typo"])
            self.assertIn("not in the builder module", str(cm.exception))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class PdfTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="osg_pdf_")
        self.cfgf = os.path.join(self.tmp, "c.toml")
        open(self.cfgf, "w").close()
        self.S = skillcfg.load_spec(EXAMPLE)
        self.paths = skillcfg.RunPaths(self.tmp.replace("\\", "/"), "p1")
        os.makedirs(self.paths.design)
        for ext in (".DSN", ".OLB"):
            open(self.paths.design + "/" + self.S.DESIGN + ext, "wb").close()
        self.args = ["--spec", EXAMPLE, "--run", "p1", "--out", self.tmp, "--config", self.cfgf]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_prepare_removes_an_earlier_result(self):
        os.makedirs(self.paths.pdf)
        pdf = self.paths.pdf + "/%s_p1.pdf" % self.S.DESIGN
        with open(pdf, "wb") as f:
            f.write(make_pdf(len(self.S.PAGES)))
        with open(self.paths.pdf + "/export_log.txt", "w") as f:
            f.write("pdf_ok=1 size=12\n")
        self.assertEqual(prepare_pdf.main(self.args + ["--check"]), 0)      # the old result passes ...
        self.assertEqual(prepare_pdf.main(self.args), 0)
        self.assertFalse(os.path.exists(pdf))
        self.assertEqual(prepare_pdf.main(self.args + ["--check"]), 1)      # ... but not after a new prepare

    def export(self, xmatic_body):
        """Run the generated export.tcl in a Tcl interpreter with XMATIC_DSN2PDF / Menu stubbed; return the log."""
        import tkinter
        self.assertEqual(prepare_pdf.main(self.args), 0)
        t = tkinter.Tcl()
        t.eval("proc XMATIC_DSN2PDF {dsn dir name a b c} {%s}" % xmatic_body)
        t.eval("proc Menu {m} {}")
        t.eval("source {%s/export.tcl}" % self.paths.pdf)
        return open(self.paths.pdf + "/export_log.txt").read()

    def test_export_success(self):
        log = self.export('set f [open [file join $dir $name] wb]; puts -nonewline $f "%PDF-1.4 x"; close $f; return ok')
        self.assertIn("pdf_ok=1", log)

    def check_with(self, data):
        os.makedirs(self.paths.pdf, exist_ok=True)
        with open(self.paths.pdf + "/%s_p1.pdf" % self.S.DESIGN, "wb") as f:
            f.write(data)
        with open(self.paths.pdf + "/export_log.txt", "w") as f:
            f.write("pdf_ok=1 size=%d\n" % len(data))
        return prepare_pdf.main(self.args + ["--check"])

    def test_good_pdf_passes(self):
        self.assertEqual(self.check_with(make_pdf(len(self.S.PAGES))), 0)

    def test_cut_off_pdf_fails_without_pymupdf_too(self):
        good = make_pdf(len(self.S.PAGES))
        with mock.patch.dict(sys.modules, {"pymupdf": None}):          # import pymupdf -> ImportError
            self.assertEqual(self.check_with(good), 0)
            self.assertEqual(self.check_with(good[: len(good) // 2]), 1)

    def test_repaired_or_wrong_page_count_fails_with_pymupdf(self):
        if not have_pymupdf():
            self.skipTest("PyMuPDF not installed")
        self.assertEqual(self.check_with(MINI_PDF), 1)                  # no xref table: PyMuPDF has to repair it
        self.assertEqual(self.check_with(make_pdf(len(self.S.PAGES) - 1)), 1)

    def test_truncated_pdf_fails_the_check_when_pymupdf_is_installed(self):
        try:
            import pymupdf  # noqa: F401
        except ImportError:
            self.skipTest("PyMuPDF not installed")
        os.makedirs(self.paths.pdf)
        with open(self.paths.pdf + "/%s_p1.pdf" % self.S.DESIGN, "wb") as f:
            f.write(b"%PDF-1.4 truncated")
        with open(self.paths.pdf + "/export_log.txt", "w") as f:
            f.write("pdf_ok=1 size=18\n")
        self.assertEqual(prepare_pdf.main(self.args + ["--check"]), 1)

    def test_export_does_not_delete_a_folder_with_the_name_of_the_pdf(self):
        """file delete -force would empty it.  A plain old file, read-only too, is still replaced."""
        import stat
        write = 'set f [open [file join $dir $name] wb]; puts -nonewline $f "%PDF-1.4 x"; close $f; return ok'
        real = prepare_pdf.main
        pdf = self.paths.pdf + "/%s_p1.pdf" % self.S.DESIGN

        def with_folder(args):
            rc = real(args)
            os.makedirs(pdf)
            with open(pdf + "/keep.txt", "w") as f:
                f.write("mine")
            return rc

        def with_read_only_file(args):
            rc = real(args)
            with open(pdf, "wb") as f:
                f.write(b"old")
            os.chmod(pdf, stat.S_IREAD)
            return rc

        with mock.patch.object(prepare_pdf, "main", with_folder):
            log = self.export(write)
        self.assertIn("pdf_ok=0 not a regular file", log)
        self.assertNotIn("pdf rc=", log)                                # the export itself was not started
        self.assertEqual(os.listdir(pdf), ["keep.txt"])
        shutil.rmtree(pdf)
        with mock.patch.object(prepare_pdf, "main", with_read_only_file):
            self.assertIn("pdf_ok=1", self.export(write))

    def test_export_error_with_a_pdf_header_left_behind_fails(self):
        log = self.export('set f [open [file join $dir $name] wb]; puts -nonewline $f "%PDF-1.4 trunc"; close $f; error broken')
        self.assertIn("rc=1", log)
        self.assertIn("pdf_ok=0", log)


class NetlistTest(unittest.TestCase):
    def test_extra_part_in_netlist_fails(self):
        S = types.SimpleNamespace(PARTS=[{"ref": "R1", "fp": "R0603"}])
        lines, bad = check_nl.compare(S, {}, {}, {"R1": "RES_R0603_10K", "MH1": "HOLE"})
        self.assertEqual(bad, 1)
        self.assertIn("MH1", "\n".join(lines))


class GenDsnResultTest(unittest.TestCase):
    def test_phase_a(self):
        self.assertEqual(gen_dsn.check_result("A", "[A_lib] rc=0 saveLib=1 badPinNumbers=0 parts={X 4 4}"), [])
        self.assertTrue(gen_dsn.check_result("A", "saveLib=0 badPinNumbers=0 parts="))
        self.assertTrue(gen_dsn.check_result("A", "saveLib=1 badPinNumbers=2 parts="))
        self.assertTrue(gen_dsn.check_result("A", "something else"))

    def test_phase_c(self):
        self.assertEqual(gen_dsn.check_result("C", "objects=812 nc=6 ncbad= save=1"), [])
        self.assertTrue(gen_dsn.check_result("C", "objects=812 nc=5 ncbad=U1.IO3 save=1"))
        self.assertTrue(gen_dsn.check_result("C", "objects=812 nc=6 ncbad= save=0"))

    def test_dry_run_and_other_phases_are_not_checked(self):
        self.assertEqual(gen_dsn.check_result("A", ""), [])
        self.assertEqual(gen_dsn.check_result("B", "placed=78"), [])


class GenDsnPagesTest(unittest.TestCase):
    def setUp(self):
        self.S = skillcfg.load_spec(EXAMPLE)

    def test_valid_pages(self):
        gen_dsn.check_pages(self.S, None)
        gen_dsn.check_pages(self.S, list(self.S.PAGES))

    def test_unknown_lowercase_or_repeated_page_is_an_error(self):
        for bad in (["io"], ["NOPE"], [self.S.PAGES[0], self.S.PAGES[0]]):
            with self.assertRaises(SystemExit):
                gen_dsn.check_pages(self.S, bad)

    def test_main_refuses_before_recording_or_sending(self):
        tmp = tempfile.mkdtemp(prefix="osg_pages_")
        try:
            cfgf = os.path.join(tmp, "c.toml")
            open(cfgf, "w").close()
            sent = []
            with mock.patch.object(gen_dsn.bridge, "send_tcl", lambda *a, **k: sent.append(a) or ""):
                for pages in ("io", "MCU MCU"):
                    with self.assertRaises(SystemExit):
                        gen_dsn.main(["D", "--spec", EXAMPLE, "--run", "pg", "--out", tmp, "--config", cfgf,
                                      "--pages", pages])
            self.assertEqual(sent, [])
            self.assertFalse(os.path.exists(os.path.join(tmp, "pg", "D_pages_started.txt")))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class GenDsnRerunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="osg_rerun_")
        self.S = skillcfg.load_spec(EXAMPLE)
        cfg = skillcfg.Config(os.path.join(self.tmp, "none.toml"), {"out_root": self.tmp})
        self.paths = skillcfg.RunPaths(cfg.out_root, "x")
        os.makedirs(self.paths.design)
        self.live = gen_dsn.Ctx(self.S, cfg, self.paths, dry=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fresh_run_passes(self):
        gen_dsn.guard_rerun(self.live, "all")
        gen_dsn.guard_rerun(self.live, "D")

    def test_all_on_an_existing_design_stops_before_phase_a(self):
        olb = self.paths.design + "/" + self.S.OLB
        for f in (self.paths.design + "/" + self.S.DESIGN + ".DSN", olb):
            open(f, "wb").close()
        with self.assertRaises(SystemExit):
            gen_dsn.guard_rerun(self.live, "all")
        self.assertTrue(os.path.exists(olb))

    def test_page_drawn_twice_is_refused(self):
        with open(gen_dsn.d_started_path(self.paths), "w") as f:
            f.write(self.S.PAGES[0] + "\n")
        with self.assertRaises(SystemExit):
            gen_dsn.guard_rerun(self.live, "D")
        other = gen_dsn.Ctx(self.S, self.live.cfg, self.paths, dry=False, pages=list(self.S.PAGES[1:]))
        gen_dsn.guard_rerun(other, "D")                     # pages not drawn yet are fine

    def test_dry_run_of_a_drawn_page_without_a_design_is_not_blocked(self):
        with open(gen_dsn.d_started_path(self.paths), "w") as f:
            f.write(" ".join(self.S.PAGES) + "\n")
        dry = gen_dsn.Ctx(self.S, self.live.cfg, self.paths, dry=True)
        gen_dsn.guard_rerun(dry, "D")

    def test_dry_run_on_an_existing_design_is_refused(self):
        open(self.paths.design + "/" + self.S.DESIGN + ".DSN", "wb").close()
        dry = gen_dsn.Ctx(self.S, self.live.cfg, self.paths, dry=True)
        for phase in ("A", "B", "C", "D", "all"):
            with self.subTest(phase), self.assertRaises(SystemExit):
                gen_dsn.guard_rerun(dry, phase)


class GenDsnExistingDesignTest(unittest.TestCase):
    """gen_dsn.main on a run that already holds a .DSN: phases A, B, all and every --dry stop before the first write."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="osg_exist_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.cfgf = os.path.join(self.tmp, "c.toml")
        open(self.cfgf, "w").close()
        self.S = skillcfg.load_spec(EXAMPLE)
        self.root = os.path.join(self.tmp, "e1")
        self.sent = []

    def make_run(self, dsn=None, started=()):
        """A finished run: every file gen_dsn could touch, with recognisable content and an old time stamp."""
        shutil.rmtree(self.root, ignore_errors=True)
        d = self.S.DESIGN
        files = ["design/" + self.S.OLB, "design/" + d + ".opj", "expected_nets.json", "pins.txt", "tcl/A_lib.tcl",
                 "tcl/B_place.tcl", "tcl/C_draw.tcl", "tcl/D_gui.tcl"]
        if dsn:
            files.append("design/" + dsn)
        for rel in files:
            self.write(rel, "keep " + rel)
        empty = {pg: [] for pg in self.S.PAGES}
        self.write("wires.json", json.dumps({"wires": empty, "aliases": empty}))
        if started:
            self.write("D_pages_started.txt", " ".join(started) + "\n")

    def write(self, rel, text):
        p = os.path.join(self.root, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", newline="\n") as f:
            f.write(text)
        os.utime(p, (1000000000, 1000000000))

    def snapshot(self):
        snap = {}
        for cur, _, names in os.walk(self.root):
            for n in names:
                p = os.path.join(cur, n)
                with open(p, "rb") as f:
                    snap[os.path.relpath(p, self.root)] = (f.read(), os.stat(p).st_mtime_ns)
        return snap

    def run_main(self, *args):
        def send(cfg, path, timeout=300, dry=False, label=None):
            if dry:
                return ""
            self.sent.append(label)
            return {"A_lib": "saveLib=1 badPinNumbers=0 parts=", "C_draw": "ncbad= save=1"}.get(label, "ok")
        with mock.patch.object(gen_dsn.bridge, "send_tcl", send):
            gen_dsn.main(list(args) + ["--spec", EXAMPLE, "--run", "e1", "--out", self.tmp, "--config", self.cfgf])

    def assert_refused(self, *args):
        before = self.snapshot()
        with self.assertRaises(SystemExit) as cm:
            self.run_main(*args)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.sent, [])
        return str(cm.exception)

    def test_live_a_b_and_all_are_refused_and_nothing_changes(self):
        for phase in ("A", "B", "all"):
            with self.subTest(phase):
                self.sent.clear()
                self.make_run(self.S.DESIGN + ".DSN")
                self.assertIn("design exists", self.assert_refused(phase))

    def test_every_dry_run_is_refused_and_nothing_changes(self):
        for phase in ("A", "B", "C", "D", "all"):
            with self.subTest(phase):
                self.sent.clear()
                self.make_run(self.S.DESIGN + ".DSN")
                self.assertIn("design exists", self.assert_refused(phase, "--dry", "--pins", PINS))

    def test_design_with_another_name_counts_too(self):
        # the run already belongs to a design: expected_nets.json of another spec would replace its own
        for args in (("A",), ("all", "--dry", "--pins", PINS)):
            with self.subTest(args[0]):
                self.sent.clear()
                self.make_run("other_design.dsn")
                self.assert_refused(*args)

    def test_unreadable_design_folder_is_refused(self):
        self.make_run()
        real = os.listdir

        def fake(path=".", *a):
            if str(path).replace("\\", "/").endswith("/e1/design"):
                raise PermissionError(13, "Access is denied")
            return real(path, *a)
        before = self.snapshot()
        with mock.patch.object(os, "listdir", fake), self.assertRaises(SystemExit):
            self.run_main("A")
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.sent, [])

    def test_repeated_phase_d_changes_nothing(self):
        self.make_run(self.S.DESIGN + ".DSN", started=self.S.PAGES)
        self.assertIn("already drew", self.assert_refused("D"))

    def test_live_c_and_d_still_work_on_the_existing_design(self):
        self.make_run(self.S.DESIGN + ".DSN")
        self.run_main("C", "--pins", PINS)
        self.run_main("D")
        self.assertEqual(self.sent, ["C_draw", "D_gui"])

    def test_without_a_design_nothing_is_blocked(self):
        for phase in ("A", "B"):
            with self.subTest(phase):
                self.sent.clear()
                self.make_run()
                self.run_main(phase)
                self.assertEqual(self.sent, [{"A": "A_lib", "B": "B_place"}[phase]])
        self.sent.clear()
        self.make_run()
        self.run_main("all", "--dry", "--pins", PINS)
        self.assertEqual(self.sent, [])
        with open(os.path.join(self.root, "expected_nets.json")) as f:
            self.assertEqual(len(json.load(f)), 58)


class RestartCaptureTest(unittest.TestCase):
    def test_only_our_capture_dialogs(self):
        ds = [{"title": "Capture Custom Launch", "pid": 100}, {"title": "Capture Custom Launch", "pid": 200},
              {"title": "x"}]
        self.assertEqual(restart_capture.own_dialogs(ds, {200}), [ds[1]])
        self.assertEqual(restart_capture.own_dialogs(ds, set()), [])

    def test_lock_files_are_deleted_in_the_named_folder_only(self):
        """A folder name with [ ] is a name, not a pattern: board[12] must not reach board1 and board2.  Every process
        call is a fake: nothing is ended and nothing is started."""
        tmp = tempfile.mkdtemp(prefix="osg_restart_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        locks = {}
        for name in ("board[12]", "board1", "board2"):
            os.mkdir(os.path.join(tmp, name))
            locks[name] = os.path.join(tmp, name, "x.DSNlck")
            open(locks[name], "wb").close()
        open(os.path.join(tmp, "capture_host.py"), "wb").close()
        cfgf = os.path.join(tmp, "c.toml")
        with open(cfgf, "w") as f:
            f.write('capbridge_dir = "%s"\n' % skillcfg.fwd(tmp))
        ran, started = [], []

        def fake_run(cmd, **k):
            ran.append(cmd)
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")
        clean = {k: v for k, v in os.environ.items() if not k.startswith("OSG_")}
        host = types.SimpleNamespace(dialogs_detailed=lambda: ([], ""), click=None)
        with mock.patch.dict(os.environ, clean, clear=True), \
                mock.patch.dict(sys.modules, {"capture_host": host}), mock.patch.object(sys, "path", list(sys.path)), \
                mock.patch.object(restart_capture.subprocess, "run", fake_run), \
                mock.patch.object(restart_capture.subprocess, "Popen", lambda cmd, **k: started.append(cmd)), \
                mock.patch.object(restart_capture.time, "sleep", lambda s: None), \
                mock.patch.object(restart_capture.bridge, "ping", lambda cfg: True):
            restart_capture.main(["--out", tmp, "--config", cfgf, os.path.join(tmp, "board[12]")])
        self.assertTrue(ran and len(started) == 1)
        self.assertEqual({n for n, p in locks.items() if os.path.exists(p)}, {"board1", "board2"})

    def test_an_install_path_that_is_a_pattern_stops_before_anything(self):
        """cadence_172_root goes into a quoted PowerShell -like pattern: SPB[12] would end the Captures of SPB1 and SPB2.
        Every process call is a fake: nothing is ended and nothing is started."""
        clean = {k: v for k, v in os.environ.items() if not k.startswith("OSG_")}
        host = types.SimpleNamespace(dialogs_detailed=lambda: ([], ""), click=None)
        cases = [("C:/EDA/%s" % n, True) for n in ("SPB[12]", "SPB[", "SPB]", "SPB*", "SPB?", "it's SPB", "SPB`1",
                                                      "it\u2018s", "it\u2019s", "it\u201as", "it\u201bs")]
        for root, refused in cases + [("C:/EDA (x86)/SPB_17.2-2016 $1", False)]:
            tmp = tempfile.mkdtemp(prefix="osg_restart_")
            self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
            open(os.path.join(tmp, "capture_host.py"), "wb").close()
            lock = os.path.join(tmp, "x.DSNlck")
            open(lock, "wb").close()
            cfgf = os.path.join(tmp, "c.toml")
            with open(cfgf, "w", encoding="utf-8") as f:
                f.write('capbridge_dir = "%s"\ncadence_172_root = "%s"\n' % (skillcfg.fwd(tmp), root))
            ran, started = [], []

            def fake_run(cmd, **k):
                ran.append(cmd)
                return types.SimpleNamespace(returncode=0, stdout="", stderr="")
            with self.subTest(root), mock.patch.dict(os.environ, clean, clear=True), \
                    mock.patch.dict(sys.modules, {"capture_host": host}), \
                    mock.patch.object(sys, "path", list(sys.path)), \
                    mock.patch.object(restart_capture.subprocess, "run", fake_run), \
                    mock.patch.object(restart_capture.subprocess, "Popen", lambda cmd, **k: started.append(cmd)), \
                    mock.patch.object(restart_capture.time, "sleep", lambda s: None), \
                    mock.patch.object(restart_capture.bridge, "ping", lambda cfg: True):
                argv = ["--out", tmp, "--config", cfgf, tmp]
                if refused:
                    with self.assertRaises(SystemExit) as stop:
                        restart_capture.main(argv)
                    self.assertIn("cadence_172_root", str(stop.exception))
                    self.assertEqual((ran, started, os.path.exists(lock)), ([], [], True))
                else:
                    restart_capture.main(argv)
                    self.assertEqual(ran[0][-1], "Get-Process | Where-Object { $_.Path -like "
                                     "'C:\\EDA (x86)\\SPB_17.2-2016 $1\\*Capture.exe' } | "
                                     "ForEach-Object { $_.Id; Stop-Process -Id $_.Id -Force }")
                    self.assertEqual((len(started), os.path.exists(lock)), (1, False))


class ConfigFileTest(unittest.TestCase):
    def test_named_config_that_does_not_exist_is_an_error(self):
        with self.assertRaises(SystemExit):
            skillcfg.require_config(os.path.join(tempfile.gettempdir(), "osg_no_such_config_42.toml"))

    def test_no_config_named_is_fine(self):
        old = os.environ.pop("OSG_CONFIG", None)
        try:
            self.assertIsNone(skillcfg.require_config(None))
        finally:
            if old is not None:
                os.environ["OSG_CONFIG"] = old


if __name__ == "__main__":
    unittest.main()

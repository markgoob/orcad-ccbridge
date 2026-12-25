"""Offline tests: no Capture, no Allegro.  Run with `python tests/run_offline.py` or `python -m pytest tests`.

1. golden   - phases A..D in dry mode, with the recorded phase B dump (fixtures/pins.txt) in place of the live
              one, reproduce fixtures A_lib/B_place/C_draw/D_gui.tcl and wires.json exactly (only run paths are
              normalised, see normalise.py)
2. nets     - expected_nets computed from the spec equal fixtures/expected_nets.json
3. bom      - bom.py grouping and CSV writers on fixtures/props.tsv reproduce bom_r14.csv / bom_r14_jlc.csv byte for byte
4. scrub    - optional: no file of the skill folder contains a string from a list you supply (OSG_SCRUB_PATTERNS)
plus: config precedence, the private Allegro home (overwrites only files that carry its marker, or that have exactly
the form it writes without that line; when it is refused, build_fp and check_fp leave every earlier file alone), the
minimal example spec, the check_nl compare logic.
"""
import ast
import contextlib
import io
import json
import re
import os
import shutil
import stat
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

import bom  # noqa: E402
import build_fp  # noqa: E402
import check_fp  # noqa: E402
import check_nl  # noqa: E402
import gen_dsn  # noqa: E402
import netrev  # noqa: E402
import skillcfg  # noqa: E402
from normalise import normalise  # noqa: E402

FIX = os.path.join(HERE, "fixtures")
EXAMPLE = os.path.join(SKILL, "examples", "esp32_pico_dcdc", "spec.py")
MINIMAL = os.path.join(SKILL, "examples", "minimal", "spec.py")
CAPLIB = "C:/Cadence/Cadence_SPB_17.2-2016/tools/capture/library"


def rd(path, mode="rb"):
    with open(path, mode) as f:
        return f.read()


def hermetic_cfg(out_root):
    """Config that ignores config.toml and OSG_* variables of the machine."""
    return skillcfg.Config(os.path.join(out_root, "no_such_config.toml"),
                           {"out_root": out_root, "capture_library": CAPLIB})


class GoldenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="osg_golden_")
        cls.S = skillcfg.load_spec(EXAMPLE)
        cfg = hermetic_cfg(cls.tmp)
        cls.paths = skillcfg.RunPaths(cfg.out_root, "r14")
        cls.ctx = gen_dsn.Ctx(cls.S, cfg, cls.paths, dry=True, pins=os.path.join(FIX, "pins.txt"))
        os.makedirs(cls.paths.design, exist_ok=True)
        gen_dsn.write_expected_nets(cls.S, cls.paths.expected)
        for name, fn in gen_dsn.PHASES:        # A, B, C, D in order: D reads the wires.json that C wrote
            fn(cls.ctx)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def norm(self, text):
        p = self.paths
        return normalise(text, p.design, p.root, self.ctx.libdir)

    def check_tcl(self, name, fixture):
        got = self.norm(rd(self.paths.tcl + "/" + name + ".tcl").decode("ascii"))
        exp = rd(os.path.join(FIX, fixture)).decode("ascii")
        if got != exp:
            gl, el = got.split("\n"), exp.split("\n")
            for i, (a, b) in enumerate(zip(gl, el), 1):
                if a != b:
                    self.fail("%s differs at line %d:\n got %r\n exp %r" % (fixture, i, a[:200], b[:200]))
            self.fail("%s differs in length: got %d lines, expected %d" % (fixture, len(gl), len(el)))

    def test_phase_a_library(self):
        self.check_tcl("A_lib", "A_lib.tcl")

    def test_phase_b_placement(self):
        self.check_tcl("B_place", "B_place.tcl")

    def test_phase_c_drawing(self):
        self.check_tcl("C_draw", "C_draw.tcl")

    def test_phase_d_gui(self):
        self.check_tcl("D_gui", "D_gui.tcl")

    def test_phase_d_commands_unchanged_from_r14(self):
        """The GUI work itself (every OPage, PlaceWire, PlaceNetAlias and per-page save, in order) is byte-for-byte
        what the verified r14 run sent; only the pass/fail bookkeeping around it changed."""
        def work(text):
            keep = []
            for l in text.split("\n"):
                if l.startswith(("if {[catch {PlaceWire ", "if {[catch {PlaceNetAlias ")):
                    keep.append(l)
                elif l.startswith('if {[catch {Menu "File::Save"} e]} { lappend bad '):
                    keep.append(l)
                elif l.startswith("if {[catch {OPage SCHEMATIC1 "):
                    keep.append(l.split("} e]}")[0])
            return keep
        got = work(self.norm(rd(self.paths.tcl + "/D_gui.tcl").decode("ascii")))
        r14 = work(rd(os.path.join(FIX, "D_gui_r14.tcl")).decode("ascii"))
        self.assertEqual(len(r14), 3 + 256 + 75 + 3)
        self.assertEqual(got, r14)


    def test_wires_json(self):
        self.assertEqual(rd(self.paths.wires), rd(os.path.join(FIX, "wires.json")))

    def test_expected_nets_file(self):
        self.assertEqual(json.loads(rd(self.paths.expected)), json.loads(rd(os.path.join(FIX, "expected_nets.json"))))

    def test_tcl_is_ascii_lf(self):
        for n in ("A_lib", "B_place", "C_draw", "D_gui"):
            b = rd(self.paths.tcl + "/" + n + ".tcl")
            b.decode("ascii")
            self.assertNotIn(b"\r", b)


class PhaseDBehaviourTest(unittest.TestCase):
    """Run the generated phase-D Tcl in a real Tcl interpreter with the Capture commands stubbed: a rejected GUI
    operation, a short page or a wrong active design must end in a Tcl ERROR (the bridge turns that into a
    non-zero exit); a clean run must not."""

    @classmethod
    def setUpClass(cls):
        try:
            import tkinter
        except ImportError:                     # pragma: no cover
            raise unittest.SkipTest("tkinter (Tcl) not available")
        cls.tkinter = tkinter
        cls.tmp = tempfile.mkdtemp(prefix="osg_dbeh_")
        S = skillcfg.load_spec(EXAMPLE)
        cfg = hermetic_cfg(cls.tmp)
        paths = skillcfg.RunPaths(cfg.out_root, "beh")
        ctx = gen_dsn.Ctx(S, cfg, paths, dry=True, pins=os.path.join(FIX, "pins.txt"))
        os.makedirs(paths.design, exist_ok=True)
        gen_dsn.write_expected_nets(S, paths.expected)
        gen_dsn.phase_c(ctx)
        gen_dsn.phase_d(ctx)
        cls.script = rd(paths.tcl + "/D_gui.tcl").decode("ascii")
        m = re.search(r"\[string toupper \[esp_activedsn\]\] ne \{([^}]*)\}", cls.script)
        cls.want = m.group(1)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_d(self, fail_at=-1, active=None, short=False):
        t = self.tkinter.Tcl()
        t.setvar("::want", active if active is not None else self.want)
        t.setvar("::fail_at", str(fail_at))
        t.setvar("::short", "1" if short else "0")
        t.eval(r"""
            set ::nw 0; set ::calls 0
            rename proc _proc
            _proc proc {name params body} {
                if {$name in {::esp_pagewires ::esp_activedsn}} return
                uplevel 1 [list _proc $name $params $body]
            }
            _proc Open {p} {}
            _proc OPage {s p} {}
            _proc PlaceWire {a b c d} { incr ::calls; if {$::calls == $::fail_at} { error "rejected" }; incr ::nw }
            _proc PlaceNetAlias {x y n} {}
            _proc Menu {m} {}
            _proc ::esp_pagewires {pg} { if {$::short && $::nw > 0} { return [expr {$::nw - 1}] }; return $::nw }
            _proc ::esp_activedsn {} { return $::want }
        """)
        return t.eval(self.script)

    def test_clean_run_passes(self):
        out = self.run_d()
        self.assertIn("saved", out)
        self.assertNotIn("FAILED", out)

    def test_rejected_wire_fails(self):
        with self.assertRaises(self.tkinter.TclError) as cm:
            self.run_d(fail_at=5)
        self.assertIn("D_gui FAILED", str(cm.exception))

    def test_short_page_fails(self):
        with self.assertRaises(self.tkinter.TclError) as cm:
            self.run_d(short=True)
        self.assertIn("D_gui FAILED", str(cm.exception))

    def test_wrong_active_design_fails(self):
        with self.assertRaises(self.tkinter.TclError) as cm:
            self.run_d(active="X:\\OTHER\\DESIGN.DSN")
        self.assertIn("WRONG ACTIVE DESIGN", str(cm.exception))


class NetsTest(unittest.TestCase):
    def test_expected_nets_match_fixture(self):
        S = skillcfg.load_spec(EXAMPLE)
        exp = json.loads(rd(os.path.join(FIX, "expected_nets.json")))
        self.assertEqual(gen_dsn.expected_nets(S), exp)
        self.assertEqual(len(exp), 58)
        self.assertEqual(len(S.PARTS), 78)

    def test_check_nl_compare_round_trip(self):
        """pstxnet.dat-like text built from the expectation parses back to it, and a wrong pin is reported."""
        S = skillcfg.load_spec(EXAMPLE)
        exp = gen_dsn.expected_nets(S)
        txt = "".join("NET_NAME\n'%s' 'X':\n C_SIGNAL='%s';\n%s\n" % (n, n, "".join(" NODE_NAME\t%s %s\n" % tuple(p.split(".")) for p in pins))
                      for n, pins in exp.items()) + "END.\n"
        got = check_nl.parse_nets(txt)
        self.assertEqual(got, exp)
        parts = {p["ref"]: "'%s@LIB'" % p["fp"] for p in S.PARTS}
        lines, bad = check_nl.compare(S, exp, got, parts)
        self.assertEqual((bad, lines), (0, []))
        got["GND"] = got["GND"][1:]
        lines, bad = check_nl.compare(S, exp, got, parts)
        self.assertEqual(bad, 1)


class BomTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="osg_bom_")
        cls.rows = bom.read_props(os.path.join(FIX, "props.tsv"))
        cls.groups = bom.group_rows(cls.rows)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_rows_match_spec(self):
        S = skillcfg.load_spec(EXAMPLE)
        self.assertEqual(len(self.rows), 78)
        self.assertEqual(bom.check_rows(S, self.rows), [])

    def test_bom_csv_byte_for_byte(self):
        out = os.path.join(self.tmp, "bom_r14.csv")
        bom.write_bom_csv(self.groups, out)
        self.assertEqual(rd(out), rd(os.path.join(FIX, "bom_r14.csv")))
        self.assertEqual(len(self.groups), 39)

    def test_jlc_csv_byte_for_byte(self):
        out = os.path.join(self.tmp, "bom_r14_jlc.csv")
        n = bom.write_jlc_csv(self.groups, out)
        self.assertEqual(rd(out), rd(os.path.join(FIX, "bom_r14_jlc.csv")))
        self.assertEqual(n, 68)

    def test_check_rows_detects_a_changed_property(self):
        S = skillcfg.load_spec(EXAMPLE)
        rows = [dict(r) for r in self.rows]
        rows[0]["LCSC"] = "C1"
        self.assertEqual(len(bom.check_rows(S, rows)), 1)


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.saved = {k: v for k, v in os.environ.items() if k.startswith("OSG_")}
        for k in self.saved:
            del os.environ[k]
        self.tmp = tempfile.mkdtemp(prefix="osg_cfg_")

    def tearDown(self):
        for k in [k for k in os.environ if k.startswith("OSG_")]:
            del os.environ[k]
        os.environ.update(self.saved)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_defaults_are_the_standard_install(self):
        c = skillcfg.Config(os.path.join(self.tmp, "none.toml"))
        self.assertEqual(c.root172, "C:/Cadence/Cadence_SPB_17.2-2016")
        self.assertEqual(c.root251, "C:/Cadence/SPB_25.1")
        self.assertEqual(c.capture172, "C:/Cadence/Cadence_SPB_17.2-2016/tools/bin/Capture.exe")
        self.assertEqual(c.capture251, "C:/Cadence/SPB_25.1/tools/bin/Capture.exe")
        self.assertEqual(c.capture_library, "C:/Cadence/Cadence_SPB_17.2-2016/tools/capture/library")
        self.assertEqual(c.port, 9925)
        # capbridge_dir defaults to the repo root two levels above the skill (<repo>/skills/orcad-schematic-gen)
        self.assertEqual(c.capbridge_dir, skillcfg.fwd(os.path.abspath(os.path.join(SKILL, "..", ".."))))

    def test_capbridge_autodetect_inside_the_repo(self):
        # Only meaningful while the skill sits in an orcad-ccbridge checkout. An installed copy
        # (~/.claude/skills/orcad-schematic-gen) has no repo above it and sets capbridge_dir (SKILL.md section 3).
        repo = os.path.abspath(os.path.join(SKILL, "..", ".."))
        if not os.path.isfile(os.path.join(repo, "modules", "catalog.tsv")):
            self.skipTest("skill is not inside an orcad-ccbridge checkout: set capbridge_dir (SKILL.md section 3)")
        c = skillcfg.Config(os.path.join(self.tmp, "none.toml"))
        self.assertTrue(os.path.isfile(c.capbridge_py), c.capbridge_py)

    def test_precedence_cli_over_env_over_file(self):
        cfgfile = os.path.join(self.tmp, "c.toml")
        with open(cfgfile, "w") as f:
            f.write('cadence_172_root = "E:/from_file"\ncapbridge_port = 1111\n')
        self.assertEqual(skillcfg.Config(cfgfile).root172, "E:/from_file")
        os.environ["OSG_CADENCE_172_ROOT"] = "F:/from_env"
        self.assertEqual(skillcfg.Config(cfgfile).root172, "F:/from_env")
        self.assertEqual(skillcfg.Config(cfgfile, {"cadence_172_root": "G:/from_cli"}).root172, "G:/from_cli")
        self.assertEqual(skillcfg.Config(cfgfile).port, 1111)
        os.environ["OSG_CAPBRIDGE_PORT"] = "2222"
        self.assertEqual(skillcfg.Config(cfgfile).port, 2222)

    def test_example_config_parses_and_equals_defaults(self):
        import tomllib
        with open(os.path.join(SKILL, "scripts", "config.example.toml"), "rb") as f:
            d = tomllib.load(f)
        for k, v in d.items():
            self.assertEqual(skillcfg.DEFAULTS[k], v, k)
        self.assertEqual(set(d), set(skillcfg.DEFAULTS))

    def test_allegro_home_env_file(self):
        c = skillcfg.Config(os.path.join(self.tmp, "none.toml"),
                            {"out_root": self.tmp, "psm_path": "E:/lib/psm;E:/lib2/psm", "pad_path": "E:/lib/pad"})
        home = skillcfg.ensure_allegro_home(c)
        env = rd(home + "/pcbenv/env", "r")
        self.assertIn("source $TELENV", env)
        self.assertIn("set psmpath = . %s E:/lib/psm E:/lib2/psm" % c.footprint_dir, env)
        self.assertIn("set padpath = . %s E:/lib/pad" % c.footprint_dir, env)


class AllegroHomeTest(unittest.TestCase):
    """ensure_allegro_home writes only over its own files: a pcbenv/env or allegro.ilinit it did not write is refused
    and both files stay as they are.  Its own means: with the marker line, or both exactly in the form it writes only
    without that line."""

    # both files as these scripts write them but without the marker line: together they count as ours too
    UNMARKED_ILINIT = (b"; Isolated startup for headless runs (HOME = this folder).\n"
                       b"; The user's or site's allegro.ilinit (other SKILL code, toolbars) is NOT loaded.\n"
                       b"OSG_ISOLATED_ILINIT = t\n")
    UNMARKED_ENV = b"source $TELENV\nset psmpath = . old/fp\nset padpath = . old/fp\nset devpath = . \n"
    USER_ENV = b"source $TELENV\nset psmpath = . my/symbols\nalias F2 zoom fit\n"
    USER_ILINIT = b'load("my/tools.il")\n'

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="osg_home_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = skillcfg.fwd(self.tmp) + "/home"
        self.penv = self.home + "/pcbenv"

    def cfg(self, psm="E:/lib/psm"):
        return skillcfg.Config(os.path.join(self.tmp, "none.toml"),
                               {"out_root": self.tmp, "allegro_home": self.home, "psm_path": psm})

    def put(self, env=None, ilinit=None):
        shutil.rmtree(self.home, ignore_errors=True)
        os.makedirs(self.penv)
        for name, data in (("env", env), ("allegro.ilinit", ilinit)):
            if data is not None:
                with open(self.penv + "/" + name, "wb") as f:
                    f.write(data)

    def files(self):
        return {n: rd(self.penv + "/" + n) for n in sorted(os.listdir(self.penv))}

    def generated(self):
        """The two files as ensure_allegro_home writes them, taken from a separate home."""
        other = self.tmp + "/generated"
        skillcfg.ensure_allegro_home(self.cfg(), home=other)
        return rd(other + "/pcbenv/env"), rd(other + "/pcbenv/allegro.ilinit")

    def assert_refused(self, label):
        before = self.files()
        with self.assertRaises(SystemExit, msg=label) as cm:
            skillcfg.ensure_allegro_home(self.cfg())
        self.assertIn("allegro_home", str(cm.exception), label)
        self.assertEqual(self.files(), before, label)

    def test_new_files_start_with_the_marker_line(self):
        skillcfg.ensure_allegro_home(self.cfg())
        got = self.files()
        self.assertEqual(sorted(got), ["allegro.ilinit", "env"])            # and no temporary file left
        for name, comment in (("env", b"#"), ("allegro.ilinit", b";")):
            first = got[name].split(b"\n")[0]
            self.assertTrue(first.startswith(comment), name)
            for word in (b"orcad-schematic-gen", b"overwritten", b"do not edit"):
                self.assertIn(word, first, name)
            self.assertNotIn(b"\r", got[name])
        self.assertIn(b"\nsource $TELENV\n", got["env"])
        self.assertTrue(got["allegro.ilinit"].endswith(b"\nOSG_ISOLATED_ILINIT = t\n"))

    def test_files_of_somebody_else_are_refused_and_unchanged(self):
        env, ilinit = self.generated()
        cases = {
            "both": (self.USER_ENV, self.USER_ILINIT),
            "env alone": (self.USER_ENV, None),
            "ilinit alone": (None, self.USER_ILINIT),
            "env, ilinit is ours": (self.USER_ENV, ilinit),
            "ilinit, env is ours": (env, self.USER_ILINIT),
            "empty env": (b"", None),
            "marker not on the first line": (b"\n" + env, None),
            "unmarked env without an ilinit": (self.UNMARKED_ENV, None),
            "unmarked ilinit with one more line": (self.UNMARKED_ENV, self.UNMARKED_ILINIT + b"x = 1\n"),
            "unmarked ilinit with CRLF": (self.UNMARKED_ENV, self.UNMARKED_ILINIT.replace(b"\n", b"\r\n")),
            "own env beside an unmarked ilinit": (self.USER_ENV, self.UNMARKED_ILINIT),
            "unmarked env with one more line": (self.UNMARKED_ENV + b"alias F2 zoom fit\n", self.UNMARKED_ILINIT),
            "unmarked env without its last line": (self.UNMARKED_ENV.rsplit(b"set ", 1)[0], self.UNMARKED_ILINIT),
            "empty env beside an unmarked ilinit": (b"", self.UNMARKED_ILINIT),
        }
        for label, (e, i) in cases.items():
            with self.subTest(label):
                self.put(e, i)
                self.assert_refused(label)

    def test_exact_ilinit_without_the_marker_is_taken_over(self):
        new = dict(zip(("env", "allegro.ilinit"), self.generated()))
        for label, unmarked_env in (("both", self.UNMARKED_ENV), ("ilinit alone", None),
                                    ("env already has the marker", self.generated()[0])):
            with self.subTest(label):
                self.put(unmarked_env, self.UNMARKED_ILINIT)
                skillcfg.ensure_allegro_home(self.cfg())
                self.assertEqual(self.files(), new)
                self.assertIn(b"do not edit", self.files()["env"].split(b"\n")[0])

    def test_marked_files_are_updated(self):
        skillcfg.ensure_allegro_home(self.cfg("lib/one"))
        skillcfg.ensure_allegro_home(self.cfg("lib/two"))
        got = self.files()
        self.assertIn(b"lib/two", got["env"])
        self.assertNotIn(b"lib/one", got["env"])
        self.assertEqual(sorted(got), ["allegro.ilinit", "env"])

    def test_a_link_is_refused(self):
        outside = self.tmp + "/outside.txt"
        for name, data in zip(("env", "allegro.ilinit"), self.generated()):
            with self.subTest(name):
                self.put()
                with open(outside, "wb") as f:              # our own content: only the link itself can be the reason
                    f.write(data.replace(b"E:/lib/psm", b"lib/linked"))
                before = rd(outside)
                link = self.penv + "/" + name
                try:
                    os.symlink(outside, link)
                except (OSError, NotImplementedError) as e:
                    self.skipTest("cannot create a symbolic link here: %s" % e)
                with self.assertRaises(SystemExit):
                    skillcfg.ensure_allegro_home(self.cfg())
                self.assertTrue(os.path.islink(link))
                self.assertEqual(rd(outside), before)
                self.assertEqual(os.listdir(self.penv), [name])

    def test_a_link_reported_by_the_file_system_is_refused(self):
        """The same rule where no link can be created: lstat reports one."""
        env, ilinit = self.generated()
        real = os.lstat
        for name in ("env", "allegro.ilinit"):
            with self.subTest(name):
                self.put(env, ilinit)

                def fake(path, *a, **k):
                    if skillcfg.fwd(path) == self.penv + "/" + name:
                        return types.SimpleNamespace(st_mode=stat.S_IFLNK | 0o777)
                    return real(path, *a, **k)
                with mock.patch.object(os, "lstat", fake), self.assertRaises(SystemExit):
                    skillcfg.ensure_allegro_home(self.cfg("lib/two"))
                self.assertEqual(self.files(), {"env": env, "allegro.ilinit": ilinit})

    def test_a_folder_in_place_of_a_file_is_refused(self):
        self.put(ilinit=self.UNMARKED_ILINIT)
        os.mkdir(self.penv + "/env")
        with self.assertRaises(SystemExit):
            skillcfg.ensure_allegro_home(self.cfg())
        self.assertEqual(rd(self.penv + "/allegro.ilinit"), self.UNMARKED_ILINIT)

    def test_a_file_that_cannot_be_checked_is_refused(self):
        env, ilinit = self.generated()
        self.put(env, ilinit)
        real = os.lstat

        def fake(path, *a, **k):
            if skillcfg.fwd(path) == self.penv + "/allegro.ilinit":
                raise PermissionError(13, "Access is denied")
            return real(path, *a, **k)
        with mock.patch.object(os, "lstat", fake), self.assertRaises(SystemExit):
            skillcfg.ensure_allegro_home(self.cfg("lib/two"))
        self.assertEqual(self.files(), {"env": env, "allegro.ilinit": ilinit})

    def test_a_failed_replace_keeps_the_old_files(self):
        env, ilinit = self.generated()
        self.put(env, ilinit)
        with mock.patch.object(os, "replace", side_effect=PermissionError(13, "in use")), self.assertRaises(SystemExit):
            skillcfg.ensure_allegro_home(self.cfg("lib/two"))
        self.assertEqual(self.files(), {"env": env, "allegro.ilinit": ilinit})      # nor a temporary file left

    def test_only_the_second_replace_fails(self):
        """env is new, allegro.ilinit still the old one, no temporary file: the next run completes the change."""
        real = os.replace
        for label, old_ilinit in (("with the marker", self.generated()[1]), ("without", self.UNMARKED_ILINIT)):
            with self.subTest(label):
                self.put(self.UNMARKED_ENV if label == "without" else self.generated()[0], old_ilinit)
                calls = []

                def fake(src, dst, *a, **k):
                    calls.append(dst)
                    if len(calls) == 2:
                        raise PermissionError(13, "in use")
                    return real(src, dst, *a, **k)
                with mock.patch.object(os, "replace", fake), self.assertRaises(SystemExit):
                    skillcfg.ensure_allegro_home(self.cfg("lib/two"))
                got = self.files()
                self.assertEqual(sorted(got), ["allegro.ilinit", "env"])
                self.assertEqual(got["allegro.ilinit"], old_ilinit)
                self.assertIn(b"lib/two", got["env"])
                skillcfg.ensure_allegro_home(self.cfg("lib/two"))
                self.assertEqual(self.files(), {"env": got["env"], "allegro.ilinit": self.generated()[1]})


class NetrevTest(unittest.TestCase):
    """netrev.py checks its input before it creates the Allegro home, and starts nothing when it has to stop."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="osg_netrev_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = self.tmp + "/home"
        cfgf = os.path.join(self.tmp, "c.toml")
        with open(cfgf, "w") as f:
            f.write('allegro_home = "%s"\n' % skillcfg.fwd(self.home))
        self.args = ["a", "--run", "n1", "--out", self.tmp, "--config", cfgf]
        self.calls = []
        clean = {k: v for k, v in os.environ.items() if not k.startswith("OSG_")}
        for p in (mock.patch.dict(os.environ, clean, clear=True),
                  mock.patch.object(netrev.subprocess, "run", self.fake_run)):
            p.start()
            self.addCleanup(p.stop)

    def fake_run(self, cmd, **k):
        self.calls.append(cmd)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    def make_input(self):
        pst = self.tmp + "/n1/nl_a/allegro"
        os.makedirs(pst)
        open(pst + "/pstxnet.dat", "wb").close()

    def test_missing_input_creates_no_allegro_home(self):
        with self.assertRaises(SystemExit) as cm:
            netrev.main(self.args)
        self.assertIn("no pstswp output", str(cm.exception))
        self.assertFalse(os.path.exists(self.home))
        self.assertEqual(self.calls, [])

    def test_good_input_creates_the_home_and_runs(self):
        self.make_input()
        self.assertEqual(netrev.main(self.args), 0)
        self.assertTrue(os.path.isfile(self.home + "/pcbenv/env"))
        self.assertEqual(len(self.calls), 1)

    def test_home_of_somebody_else_stops_before_netrev_runs(self):
        self.make_input()
        os.makedirs(self.home + "/pcbenv")
        with open(self.home + "/pcbenv/env", "wb") as f:
            f.write(b"source $TELENV\n")
        with self.assertRaises(SystemExit):
            netrev.main(self.args)
        self.assertEqual(self.calls, [])
        self.assertEqual(rd(self.home + "/pcbenv/env"), b"source $TELENV\n")


class BuildFpTest(unittest.TestCase):
    """build_fp and check_fp check the Allegro home before they delete or rewrite a file of an earlier run."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="osg_build_fp_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        base = skillcfg.fwd(self.tmp)
        self.penv, fpdir = base + "/home/pcbenv", base + "/fp"
        self.cfg = skillcfg.Config(os.path.join(self.tmp, "none.toml"),
                                   {"out_root": base, "allegro_home": base + "/home", "footprint_dir": fpdir})
        self.log = fpdir + "/src/OLD.log"
        self.old = {fpdir + "/OLD.dra": b"old dra", fpdir + "/OLD.psm": b"old psm", self.log: b"old log"}
        os.makedirs(self.penv)
        os.makedirs(fpdir + "/src")
        for path, data in self.old.items():
            with open(path, "wb") as f:
                f.write(data)
        self.left_at_start = []                 # per Allegro start: which old files were still there
        p = mock.patch.object(build_fp.subprocess, "run", self.fake_run)
        p.start()
        self.addCleanup(p.stop)

    def fake_run(self, cmd, **k):
        self.left_at_start.append([path for path in self.old if os.path.exists(path)])
        return types.SimpleNamespace(returncode=1, stdout="", stderr="")

    def test_refused_home_keeps_the_old_footprint(self):
        with open(self.penv + "/env", "wb") as f:
            f.write(b"source $TELENV\n")
        with self.assertRaises(SystemExit) as cm:
            build_fp.run(self.cfg, "OLD", self.tmp + "/OLD.scr", self.log)
        self.assertIn("allegro_home", str(cm.exception))
        self.assertEqual({path: rd(path) for path in self.old if os.path.exists(path)}, self.old)
        self.assertEqual(rd(self.penv + "/env"), b"source $TELENV\n")
        self.assertEqual(self.left_at_start, [])

    def main_args(self):
        """Command-line arguments for build_fp and check_fp that use the same folders as self.cfg."""
        builders = self.tmp + "/builders.py"
        with open(builders, "w") as f:
            f.write("SOURCES = {'OLD': 'x'}\ndef old():\n    return 'OLD', []\nBUILDERS = [old]\n")
        cfgf = self.tmp + "/c.toml"
        with open(cfgf, "w") as f:
            f.write('allegro_home = "%s"\nfootprint_dir = "%s"\n' % (self.cfg.allegro_home, self.cfg.footprint_dir))
        return ["--builders", builders, "--out", skillcfg.fwd(self.tmp), "--config", cfgf]

    def test_refused_home_stops_main_before_anything_is_rewritten(self):
        """build_fp.main must not overwrite the .il/.scr, check_fp.main must not delete dump.txt."""
        clean = {k: v for k, v in os.environ.items() if not k.startswith("OSG_")}
        src = self.cfg.footprint_dir + "/src/OLD"
        work = skillcfg.fwd(self.tmp) + "/fpcheck"
        os.makedirs(work)
        for path in (src + ".il", src + ".scr", work + "/dump.txt"):
            self.old[path] = b"old " + path[-4:].encode()
        with open(self.penv + "/env", "wb") as f:
            f.write(b"source $TELENV\n")
        for module in (build_fp, check_fp):
            with self.subTest(module.__name__):
                for path, data in self.old.items():
                    with open(path, "wb") as f:
                        f.write(data)
                with mock.patch.dict(os.environ, clean, clear=True), self.assertRaises(SystemExit) as cm:
                    module.main(self.main_args())
                self.assertIn("allegro_home", str(cm.exception))
                self.assertEqual({path: rd(path) for path in self.old if os.path.exists(path)}, self.old)
        self.assertEqual(self.left_at_start, [])

    def test_old_files_are_gone_before_allegro_starts(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(build_fp.run(self.cfg, "OLD", self.tmp + "/OLD.scr", self.log))
        self.assertEqual(self.left_at_start, [[]])


class MinimalSpecTest(unittest.TestCase):
    """The template spec generates all four phases in dry mode (pins synthesised from measured offsets)."""

    OFFSETS = {"HEADER 2": {"1": (60, 20), "2": (60, 30)}, "R": {"1": (10, -10), "2": (10, 40)},
               "CAP NP": {"1": (10, -10), "2": (10, 20)}, "TP": {"1": (0, 20)}}

    def test_resistor_part_number_matches_its_value(self):
        """R1 is 1K: its part number is the one the full example uses for its 1K resistors, not a 10K one."""
        S = skillcfg.load_spec(MINIMAL)
        full = skillcfg.load_spec(EXAMPLE)
        r1 = next(p for p in S.PARTS if p["ref"] == "R1")
        self.assertEqual(r1["value"], "1K")
        props = S.bom_props(r1)
        self.assertEqual((props["LCSC"], props["MPN"]), ("C21190", "0603WAF1001T5E"))
        self.assertEqual({p["value"] for p in full.PARTS if full.bom_props(p).get("LCSC") == props["LCSC"]}, {"1K"})

    def test_dry_generation(self):
        tmp = tempfile.mkdtemp(prefix="osg_min_")
        try:
            S = skillcfg.load_spec(MINIMAL)
            pins = os.path.join(tmp, "pins.txt")
            with open(pins, "w", newline="\n") as f:
                for p in S.PARTS:
                    for pn, (dx, dy) in self.OFFSETS[p["part"]].items():
                        f.write("%s\t%s\t%d\t%d\n" % (p["ref"], pn, p["x"] + dx, p["y"] + dy))
            cfg = hermetic_cfg(tmp)
            paths = skillcfg.RunPaths(cfg.out_root, "m1")
            ctx = gen_dsn.Ctx(S, cfg, paths, dry=True, pins=pins)
            os.makedirs(paths.design)
            gen_dsn.write_expected_nets(S, paths.expected)
            for _, fn in gen_dsn.PHASES:
                fn(ctx)
            for n in ("A_lib", "B_place", "C_draw", "D_gui"):
                rd(paths.tcl + "/" + n + ".tcl").decode("ascii")
            c = rd(paths.tcl + "/C_draw.tcl").decode("ascii")
            self.assertIn("esp_offl $PG $ST $OPL {OUT}", c)           # left-side off-page = mirrored OFFPAGELEFT-L
            wj = json.loads(rd(paths.wires))
            self.assertTrue(wj["wires"]["MAIN"])
            self.assertEqual([a[2] for a in wj["aliases"]["MAIN"]], ["OUT", "OUT"])
            self.assertEqual(json.loads(rd(paths.expected)),
                             {"GND": ["C1.2", "J1.2"], "OUT": ["C1.1", "R1.2", "TP1.1"], "VIN": ["J1.1", "R1.1"]})
            d = rd(paths.tcl + "/D_gui.tcl").decode("ascii")
            self.assertIn("OPage SCHEMATIC1 MAIN", d)
            self.assertIn('Menu "File::Save"', d)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class ChildOutputTest(unittest.TestCase):
    """Windows tools write their messages in the console code page.  In Python's UTF-8 mode (the default from 3.15)
    such text fails to decode, and without errors="replace" the reader thread dies and stdout comes back as None."""

    TEXT_MODE = {"text", "universal_newlines", "encoding", "errors"}
    SPAWNS = {"run", "Popen", "check_output", "check_call", "call"}

    def calls(self, source):
        """(line, errors value or None) of every subprocess call in text mode, whatever name it was imported under.
        Not seen: a function imported under another name that is only given encoding= or errors=, and keywords in **kw."""
        out = []
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
            kw = {k.arg: k.value for k in node.keywords}
            on = {k for k in self.TEXT_MODE & set(kw)       # text=False and encoding=None do not ask for text
                  if not (isinstance(kw[k], ast.Constant) and kw[k].value in (False, None))}
            if on and (name in self.SPAWNS or on & {"text", "universal_newlines"}):
                v = kw.get("errors")
                out.append((node.lineno, v.value if isinstance(v, ast.Constant) else None))
        return out

    def test_the_scan_sees_the_value_of_errors(self):
        for source, want in (('subprocess.run(x, text=True, errors="strict")', [(1, "strict")]),
                             ('subprocess.run(x, encoding="utf-8")', [(1, None)]),
                             ('subprocess.run(x, text=True, errors="replace")', [(1, "replace")]),
                             ('subprocess.run(x, capture_output=True)', []),
                             ('from subprocess import run\nrun(x, text=True)', [(2, None)]),
                             ('from subprocess import run as go\ngo(x, text=True)', [(2, None)]),
                             ('import subprocess as sp\nsp.run(x, encoding="utf-8")', [(2, None)]),
                             ('subprocess.run(x, text=False)', []),
                             ('subprocess.run(x, text=False, encoding=None)', []),
                             ('subprocess.run(x, text=False, encoding="utf-8")', [(1, None)]),
                             ('open(x, encoding="utf-8")', [])):
            with self.subTest(source):
                self.assertEqual(self.calls(source), want)

    def test_text_mode_calls_replace_undecodable_text(self):
        scripts = os.path.join(SKILL, "scripts")
        seen = 0
        for name in sorted(os.listdir(scripts)):
            if not name.endswith(".py"):
                continue
            with open(os.path.join(scripts, name), encoding="utf-8") as fh:
                found = self.calls(fh.read())
            for line, errors in found:
                seen += 1
                with self.subTest(script=name, line=line):
                    self.assertEqual(errors, "replace")
        self.assertGreater(seen, 0)


class ScrubTest(unittest.TestCase):
    def patterns(self):
        # Optional check.  Point OSG_SCRUB_PATTERNS at a plain-text file of strings you do not want in the
        # package (for example your own paths or account names), one literal string per line.  Keep that file
        # outside the skill folder, or the check would find the list itself.  Without it, or when the path does not
        # exist, this test is skipped.  Only ASCII strings are found: the files are read as latin-1.
        p = os.environ.get("OSG_SCRUB_PATTERNS")
        if not (p and os.path.isfile(p)):
            self.skipTest("OSG_SCRUB_PATTERNS not set, or not an existing file: no list of unwanted strings to check against")
        raw = rd(p)
        pats = [l.strip() for l in raw.decode("utf-8-sig").splitlines() if l.strip()]    # PowerShell 5.1 writes a BOM
        self.assertGreaterEqual(len(pats), 5)
        return pats

    def test_a_list_saved_with_a_bom_keeps_its_first_string(self):
        want = ["made-up-string-%d" % i for i in range(1, 6)]
        for bom in (b"", b"\xef\xbb\xbf"):
            fd, path = tempfile.mkstemp(prefix="osg_scrub_", suffix=".txt")
            self.addCleanup(os.remove, path)
            with os.fdopen(fd, "wb") as f:
                f.write(bom + "\r\n".join(want).encode("ascii") + b"\r\n")
            with self.subTest(bom=bom), mock.patch.dict(os.environ, {"OSG_SCRUB_PATTERNS": path}):
                self.assertEqual(self.patterns(), want)

    def test_no_private_strings_in_the_skill_folder(self):
        pats = [p.lower() for p in self.patterns()]
        hits = []
        for root, dirs, files in os.walk(SKILL):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git")]
            for fn in files:
                path = os.path.join(root, fn)
                low = rd(path).decode("latin-1").lower()
                for p in pats:
                    if p in low:
                        hits.append("%s: %s" % (os.path.relpath(path, SKILL), "<pattern #%d>" % (pats.index(p) + 1)))
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()

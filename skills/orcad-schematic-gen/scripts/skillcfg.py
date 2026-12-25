"""Shared configuration, run layout and spec loading for the orcad-schematic-gen scripts.

Precedence for every setting: command-line option > environment variable OSG_<KEY> > config.toml > default.
The defaults are those of a standard Cadence installation; no machine specific path lives in this package.

Run layout (everything a pipeline run produces stays under one folder):
    <out_root>/<run>/design/        .DSN .OLB .opj written by Capture
    <out_root>/<run>/tcl/           the Tcl each phase sends to Capture
    <out_root>/<run>/pins.txt       phase B hot-spot dump
    <out_root>/<run>/wires.json     wires + aliases computed by phase C
    <out_root>/<run>/expected_nets.json
    <out_root>/<run>/nl_<tag>/      pstswp acceptance copies
    <out_root>/<run>/netrev/        netrev output
    <out_root>/<run>/bom/           BOM outputs
    <out_root>/<run>/pdf/           25.1 PDF export folder
"""
import importlib.util
import os
import re
import stat
import sys
import tempfile
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)

DEFAULTS = {
    "cadence_172_root": "C:/Cadence/Cadence_SPB_17.2-2016",
    "cadence_251_root": "C:/Cadence/SPB_25.1",
    "capture_172_exe": "",
    "capture_251_exe": "",
    "capture_library": "",
    "capbridge_dir": "",
    "capbridge_port": 9925,
    "out_root": "out",
    "allegro_product": "PCB_librarian_expert",
    "allegro_home": "",
    "footprint_dir": "",
    "psm_path": "",
    "pad_path": "",
    "dev_path": "",
}


def fwd(p):
    """Forward-slash form (what Tcl, Allegro .scr and config files want)."""
    return str(p).replace("\\", "/")


def bs(p):
    """Backslash form (what PowerShell and Windows command lines want)."""
    return str(p).replace("/", "\\")


def _load_toml(path):
    if path and os.path.isfile(path):
        with open(path, "rb") as f:
            return tomllib.load(f)
    return {}


def require_config(path):
    """A config file the user named (--config or OSG_CONFIG) must exist; a typo would otherwise silently fall back to
    the defaults (and, for restart_capture.py, to the default Capture install).  Returns the path."""
    path = path or os.environ.get("OSG_CONFIG")
    if path and not os.path.isfile(path):
        raise SystemExit("config file not found: %s" % path)
    return path


class Config:
    def __init__(self, config_path=None, overrides=None):
        path = config_path or os.environ.get("OSG_CONFIG") or os.path.join(HERE, "config.toml")
        self.path = path if os.path.isfile(path) else None
        file_vals = _load_toml(path)
        vals = dict(DEFAULTS)
        for k in DEFAULTS:
            if k in file_vals and file_vals[k] != "":
                vals[k] = file_vals[k]
            env = os.environ.get("OSG_" + k.upper())
            if env not in (None, ""):
                vals[k] = env
        for k, v in (overrides or {}).items():
            if v not in (None, ""):
                vals[k] = v
        self.v = vals
        self.v["capbridge_port"] = int(self.v["capbridge_port"])

    # ---- Cadence installs
    @property
    def root172(self):
        return fwd(self.v["cadence_172_root"])

    @property
    def root251(self):
        return fwd(self.v["cadence_251_root"])

    @property
    def capture172(self):
        return fwd(self.v["capture_172_exe"] or self.root172 + "/tools/bin/Capture.exe")

    @property
    def capture251(self):
        return fwd(self.v["capture_251_exe"] or self.root251 + "/tools/bin/Capture.exe")

    @property
    def capture_library(self):
        return fwd(self.v["capture_library"] or self.root172 + "/tools/capture/library")

    @property
    def capbridge_dir(self):
        d = self.v["capbridge_dir"]
        if d:
            return fwd(os.path.abspath(d))
        repo = os.path.abspath(os.path.join(SKILL_DIR, "..", ".."))     # <repo>/skills/orcad-schematic-gen
        return fwd(repo)

    @property
    def capbridge_py(self):
        return self.capbridge_dir + "/capbridge.py"

    @property
    def port(self):
        return self.v["capbridge_port"]

    # ---- output
    @property
    def out_root(self):
        return fwd(os.path.abspath(self.v["out_root"]))

    @property
    def allegro_product(self):
        return self.v["allegro_product"]

    @property
    def allegro_home(self):
        return fwd(os.path.abspath(self.v["allegro_home"])) if self.v["allegro_home"] else self.out_root + "/allegro_home"

    @property
    def footprint_dir(self):
        return fwd(os.path.abspath(self.v["footprint_dir"])) if self.v["footprint_dir"] else self.out_root + "/footprints"

    @staticmethod
    def _split(s):
        return [fwd(x.strip()) for x in str(s).split(";") if x.strip()]

    @property
    def psm_path(self):
        return self._split(self.v["psm_path"])

    @property
    def pad_path(self):
        return self._split(self.v["pad_path"])

    @property
    def dev_path(self):
        return self._split(self.v["dev_path"])


class RunPaths:
    """All folders/files of one run, forward-slash strings."""

    def __init__(self, out_root, run):
        self.run = run
        self.root = fwd(os.path.abspath(out_root)) + "/" + run
        self.design = self.root + "/design"
        self.tcl = self.root + "/tcl"
        self.pins = self.root + "/pins.txt"
        self.wires = self.root + "/wires.json"
        self.expected = self.root + "/expected_nets.json"
        self.bom = self.root + "/bom"
        self.netrev = self.root + "/netrev"
        self.pdf = self.root + "/pdf"

    def nl(self, tag):
        return self.root + "/nl_" + tag


def load_spec(path):
    """Import a .py file as a module (a spec is plain Python data, see examples/; footprint builders likewise)."""
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise SystemExit("spec not found: " + path)
    mspec = importlib.util.spec_from_file_location("osg_spec_" + str(abs(hash(path))), path)
    mod = importlib.util.module_from_spec(mspec)
    sys.modules[mspec.name] = mod
    mspec.loader.exec_module(mod)
    return mod


def add_common_args(ap, need_spec=True):
    ap.add_argument("--spec", default=os.environ.get("OSG_SPEC"), required=False,
                    help="path of the spec .py file (env OSG_SPEC)" + ("" if need_spec else " [optional here]"))
    ap.add_argument("--run", default=os.environ.get("OSG_RUN", "r1"), help="run name, e.g. r1 (env OSG_RUN)")
    ap.add_argument("--out", default=None, help="output root (config out_root, env OSG_OUT_ROOT)")
    ap.add_argument("--config", default=None, help="config .toml (env OSG_CONFIG; default scripts/config.toml)")


def resolve(args, need_spec=True):
    """Return (Config, RunPaths, spec module or None) from parsed common args."""
    cfg = Config(require_config(args.config), {"out_root": args.out})
    paths = RunPaths(cfg.out_root, args.run)
    spec = None
    if args.spec:
        spec = load_spec(args.spec)
    elif need_spec:
        raise SystemExit("--spec <spec.py> is required (or set OSG_SPEC)")
    return cfg, paths, spec


# First line of every file ensure_allegro_home writes ("#" starts a comment in env, ";" in allegro.ilinit).  A file
# without it belongs to somebody else and is not overwritten (one exception, see ILINIT_BODY).
HOME_MARK = "orcad-schematic-gen: generated file, overwritten on every run, do not edit by hand"
ENV_MARK = "# " + HOME_MARK + "\n"
ILINIT_MARK = "; " + HOME_MARK + "\n"
# Exactly this content without a marker line also counts as ours, together with an env beside it that is missing,
# marked, or has the four lines of UNMARKED_ENV and nothing else.  The paths in those lines are not checked: they are
# replaced by the configured ones.
ILINIT_BODY = ("; Isolated startup for headless runs (HOME = this folder).\n"
               "; The user's or site's allegro.ilinit (other SKILL code, toolbars) is NOT loaded.\n"
               "OSG_ISOLATED_ILINIT = t\n")
UNMARKED_ENV = re.compile(rb"source \$TELENV\nset psmpath = \. [^\r\n]*\nset padpath = \. [^\r\n]*\n"
                          rb"set devpath = \. [^\r\n]*\n")


def _refuse_home(path, why):
    raise SystemExit("%s: %s.  pcbenv/env and pcbenv/allegro.ilinit were left as they are.  allegro_home must be a "
                     "private folder that only these scripts use, not the HOME of your own Allegro: set another "
                     "allegro_home, or leave it empty for the default <out_root>/allegro_home." % (path, why))


def _read_own_candidate(path):
    """Bytes of an existing plain file, None if there is none.  A link, a folder or an unreadable file is refused."""
    try:
        mode = os.lstat(path).st_mode
        if stat.S_ISLNK(mode):
            _refuse_home(path, "is a link")
        if not stat.S_ISREG(mode):
            _refuse_home(path, "is not a plain file")
        with open(path, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None
    except OSError as e:
        _refuse_home(path, "cannot be checked (%s)" % e)


def ensure_allegro_home(cfg, home=None):
    """Create the private HOME that isolates headless Allegro/netrev from the user's or site's allegro.ilinit
    (which may load other SKILL code) and gives them the footprint search paths.

    Overwrites pcbenv/env and pcbenv/allegro.ilinit only when they are its own: the first line is the marker, or
    allegro.ilinit is byte for byte ILINIT_BODY, without a marker, and env is missing, marked or matches UNMARKED_ENV.
    Both files are checked before either is written; anything else ends the script and leaves both unchanged."""
    home = home or cfg.allegro_home
    penv = home + "/pcbenv"
    env, ilinit = penv + "/env", penv + "/allegro.ilinit"
    fp = cfg.footprint_dir
    new_env = (ENV_MARK + "source $TELENV\n"
               + "set psmpath = . %s\n" % " ".join([fp] + cfg.psm_path)
               + "set padpath = . %s\n" % " ".join([fp] + cfg.pad_path)
               + "set devpath = . %s\n" % " ".join(cfg.dev_path)).encode("ascii")
    new_ilinit = (ILINIT_MARK + ILINIT_BODY).encode("ascii")

    old_env, old_ilinit = _read_own_candidate(env), _read_own_candidate(ilinit)
    unmarked_version = old_ilinit == ILINIT_BODY.encode("ascii")
    not_ours = "exists and was not written by orcad-schematic-gen (no marker on its first line)"
    if old_ilinit is not None and not unmarked_version and not old_ilinit.startswith(ILINIT_MARK.encode("ascii")):
        _refuse_home(ilinit, not_ours)
    if (old_env is not None and not old_env.startswith(ENV_MARK.encode("ascii"))
            and not (unmarked_version and UNMARKED_ENV.fullmatch(old_env))):
        _refuse_home(env, not_ours)

    # Both new files are complete on disk before the first one is replaced.  env goes first: if the second replace
    # fails, an allegro.ilinit without a marker is still there to identify the folder on the next run.
    staged = []
    try:
        os.makedirs(penv, exist_ok=True)
        for path, data in ((env, new_env), (ilinit, new_ilinit)):
            fd, tmp = tempfile.mkstemp(prefix="osg_", suffix=".tmp", dir=penv)
            staged.append((tmp, path))
            with os.fdopen(fd, "wb") as f:
                f.write(data)
        for tmp, path in staged:
            os.replace(tmp, path)
    except OSError as e:
        raise SystemExit("cannot write the private Allegro home %s: %s" % (home, e))
    finally:
        for tmp, _ in staged:
            if os.path.exists(tmp):
                os.remove(tmp)
    return home


load_module = load_spec

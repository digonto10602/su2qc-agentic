"""Shared helpers of the milestone-3 acceptance tests (prompts/003-m3-plan.md, section "Interface").

Run one file:

    nice -n 10 taskset -c <cores of config/resources.json> /usr/bin/python3 -I -B -m unittest discover \
        -s tests/acceptance/m3 -p 'test_m3_*.py' -v

or, as the tester does, every id through the 2-minute wrapper:

    /usr/bin/python3 -I -B conductor.py test2m --start-dir tests/acceptance/m3 <module.Class.method> ...

Conventions are those of tests/acceptance/m2/_m2util.py (whose helpers are reused, not copied): production
modules are imported lazily through api(), so collecting never fails on a missing module; temporary files go
to <project>/scratch/m3-tests/<unique>/ and are removed; the clones under work/ are never written; expected
values are read from files of the clones (never typed).  Nothing here uses the network, a vendor account, a
scheduler or the graphics card.  `ssh-keygen` is only ever called with `-f <file inside the test folder>`.
"""
import ast
import html.parser
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _other in ("m1", "m2"):                     # the locked helper modules of the earlier milestones
    _p = str(HERE.parent / _other)
    if _p not in sys.path:
        sys.path.append(_p)

import _m1util as m1                            # noqa: E402  (keys, signatures, approvals)
import _m2util as m2                            # noqa: E402  (clones, requests, family and count readers)

ROOT = m2.ROOT
CLONE_SKQD, CLONE_ENC = m2.CLONE_SKQD, m2.CLONE_ENC
PY, CONDUCTOR, BUSY = m2.PY, m2.CONDUCTOR, m2.BUSY
api, load, load_gz, dump, rel, sha256_file = m2.api, m2.load, m2.load_gz, m2.dump, m2.rel, m2.sha256_file
clone_status, ladder_request, not_busy, last_record = m2.clone_status, m2.ladder_request, m2.not_busy, m2.last_record

Q_DIR = CLONE_SKQD / "data" / "quantinuum"                    # stored Quantinuum circuits: circuits_2x<Lx>/
IBM_PREP = CLONE_SKQD / "data" / "hardware" / "H0_2x2_prep"   # stored IBM circuit set of the 2x2 hardware run
IBM_COUNTS = CLONE_SKQD / "data" / "hardware" / "H0_2x2_ibm_kingston" / "counts"
H0_MODEL = CLONE_SKQD / "data" / "hardware" / "H0_model"      # stored seeded Aer samples (made on the laptop)
NOISE_SPECS = CLONE_SKQD / "2x4_compression_using_ai_v1" / "noise" / "data"
VENDOR_OF_SPEC = {"ibm": "device_specs_ibm.json", "quantinuum": "device_specs_quantinuum.json",
                  "ionq": "device_specs_ionq.json"}


def tmpdir(test):
    d = ROOT / "scratch" / "m3-tests" / f"{type(test).__name__}-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    d.mkdir(parents=True)
    test.addCleanup(shutil.rmtree, str(d), True)
    return d


def vendor_request(vendor, Lx=2, **more):
    """A ladder request at the stored coupling that names one vendor (plan 003: stages 8-13 need it)."""
    return ladder_request(Lx, vendor=vendor, **more)


def run_pipeline(test, request, **kw):
    """engine.pipeline.run into a scratch runs folder and ledger; the clone must stay untouched."""
    tmp = tmpdir(test)
    before = clone_status()
    kw.setdefault("project_root", str(ROOT))
    # one coverage cache for all tests (keyed by content, written atomically: METHODS section 20); a test that
    # wants the default place (<runs_dir>/_cache) passes cache_dir=None
    kw.setdefault("cache_dir", str(ROOT / "scratch" / "m3-tests" / "_cache"))
    out = api("pipeline").run(request, runs_dir=str(tmp / "runs"), ledger_path=str(tmp / "ledger.jsonl"), **kw)
    test.assertEqual(clone_status(), before, "the pipeline changed the clone")
    stages_not_busy(test, out)
    return out, tmp


def stages_not_busy(test, out):
    """Kickoff rule 5: a machine that is busy is not a code defect; say so in the wrapper's words."""
    for s in out["stages"]:
        if s["status"] == "WAIT":
            test.fail(f"{BUSY} - wait and run this test again: {s['why']}")
        for t in walk_tasks(s.get("result")):
            if t.get("status") == "REFUSED" and t.get("refused_by") in ("memory", "cores"):
                test.fail(f"{BUSY} - wait and run this test again: {t.get('reason')}")


def walk_tasks(node):
    """Every dictionary below `node` that looks like a task result (has status and refused_by)."""
    if isinstance(node, dict):
        if "status" in node and "refused_by" in node:
            yield node
        for v in node.values():
            yield from walk_tasks(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk_tasks(v)


def cli(*args, timeout=300):
    return subprocess.run([PY, "-I", "-B", str(CONDUCTOR), *map(str, args)], capture_output=True, text=True,
                          timeout=timeout)


def ledger_records(path):
    led = api("ledger").Ledger(str(path))
    led.verify()
    return {e["seq"]: e["record"] for e in led.entries()}


def registry():
    R = api("registry")
    envs = R.load_environments(str(ROOT / "projects" / "environments.json"))
    return R, envs, R.load_registry(str(ROOT / "projects" / "su2qc-skqd" / "registry"), environments=envs)


# ------------------------------------------------------------------ the tests' own reading of the stored circuits
def quantinuum_index(Lx=2):
    return load(Q_DIR / f"circuits_2x{Lx}" / "index.json")


def quantinuum_ids(Lx=2):
    idx = quantinuum_index(Lx)
    return list(idx["circuits"]) + list(idx["calibration"])


def quantinuum_manifest(cid, Lx=2):
    return load(Q_DIR / f"circuits_2x{Lx}" / f"{cid}.manifest.json")


def qasm_counts(text):
    """Native gates of a Quantinuum QASM file (hqslib1), counted from the text: one statement per line."""
    return {"n_zz": len(re.findall(r"^(?:RZZ|ZZ)\b", text, re.M)), "n_phasedx": len(re.findall(r"^U1q\(", text, re.M)),
            "n_rz": len(re.findall(r"^rz\(", text, re.M)), "n_meas": len(re.findall(r"^measure\b", text, re.M))}


def ibm_index():
    return load(IBM_PREP / "index.json")


def ibm_manifest(cid):
    return load(IBM_PREP / "circuits" / f"{cid}.json")


IBM_INT_FIELDS = ("cz", "depth", "n_delays", "ops", "physical_qubits", "logical_to_physical",
                  "measurement_map_clbit_to_physical")        # the fields of scripts/h0_compare_prep.py, plus ops
IBM_FLOAT_FIELDS = ("T_s", "scheduled_duration_s")


def counter_overlap(a, b):
    """Number of shots two count tables share: sum over keys of the smaller count."""
    return sum(min(v, b.get(k, 0)) for k, v in a.items())


def counter_distance(a, b):
    """Number of shots by which two count tables differ: sum over keys of |difference|."""
    return sum(abs(a.get(k, 0) - b.get(k, 0)) for k in set(a) | set(b))


def stored_aer_sample(chunk=0, seed_base=11, shots=2000):
    return load(H0_MODEL / f"aer_echo_chunk{chunk}_seed{seed_base + chunk * shots}_{shots}shots.json")


# ------------------------------------------------------------------ a made-up clone (never the real one)
def link_clone(test, replace=None, drop=()):
    """A folder that looks like the su2qc-skqd clone: every top-level entry is a symbolic link to the real
    (read-only) one, except the paths in `replace` ({relative path: bytes}), which are real files with made-up
    content placed in real folders whose other entries are links again, and the paths in `drop`, which are
    absent.  Returns {"su2qc-skqd": <folder>, "su2qc-encoding": <real clone>}."""
    fake = tmpdir(test) / "skqd"
    fake.mkdir()
    special = {Path(p).parts: data for p, data in (replace or {}).items()}
    special.update({Path(p).parts: None for p in drop})

    def fill(real_dir, fake_dir, prefix):
        for name in sorted(os.listdir(real_dir)):
            if name == ".git":
                continue
            here = prefix + (name,)
            below = [k for k in special if k[:len(here)] == here]
            if here in special:
                if special[here] is not None:
                    (fake_dir / name).write_bytes(special[here])
            elif below:
                (fake_dir / name).mkdir()
                fill(real_dir / name, fake_dir / name, here)
            else:
                os.symlink(str(real_dir / name), str(fake_dir / name))
        for parts, data in special.items():                   # new files that do not exist in the real clone
            if parts[:-1] == prefix and data is not None and not (fake_dir / parts[-1]).exists():
                (fake_dir / parts[-1]).write_bytes(data)

    fill(CLONE_SKQD, fake, ())
    return {"su2qc-skqd": str(fake), "su2qc-encoding": str(CLONE_ENC)}


def as_bytes(obj):
    return json.dumps(obj, indent=1).encode()


# ------------------------------------------------------------------ static check: what a file may import
def imported_modules(path):
    """Top-level names of every module a Python file imports (anywhere in the file)."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


NETWORK_MODULES = {"socket", "ssl", "http", "urllib", "ftplib", "smtplib", "xmlrpc", "asyncio", "requests",
                   "httpx", "aiohttp", "websockets", "qiskit_ibm_runtime", "pytket", "qnexus", "ionq", "boto3",
                   "azure", "braket", "paramiko"}


# ------------------------------------------------------------------ the tests' own reading of a generated page
NUMBER_FORMAT = re.compile(r"^\.(?:[1-9]|1\d)[efg]$")       # 1 to 19 digits; ".0f" would hide every digit
DECIMAL_TEXT = re.compile(r"\d\.\d|\d[eE][+-]?\d|\d\s*%")
ID_TAGS = {"code", "a", "th", "h1", "h2", "h3", "h4", "summary", "title", "time"}
VOID_TAGS = {"meta", "link", "br", "hr", "img", "input", "col", "wbr", "source", "track", "area", "base", "embed"}


def format_number(value, fmt):
    """The text a generated page must show for a JSON value (docs/METHODS.md section 19): an integer as
    written; a decimal number as Python's shortest round-trip text, or with the stated format."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"not a number: {value!r}")
    if fmt in (None, ""):
        return repr(value) if isinstance(value, float) else str(value)
    if not NUMBER_FORMAT.match(fmt):
        raise ValueError(f"format {fmt!r} is not allowed")
    return format(value, fmt)


def resolve_pointer(doc, pointer):
    """RFC 6901; a JSON-lines file is read as the list of its lines."""
    if pointer == "":
        return doc
    node = doc
    for raw in pointer.split("/")[1:]:
        key = raw.replace("~1", "/").replace("~0", "~")
        node = node[int(key)] if isinstance(node, list) else node[key]
    return node


def read_source(path):
    text = Path(path).read_text(encoding="utf-8")
    if str(path).endswith(".jsonl"):
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    return json.loads(text)


class PageReader(html.parser.HTMLParser):
    """Collects (a) every number element <span class="n" data-src data-ptr [data-fmt]>text</span> and every
    quoted text <span class="t" data-src data-ptr>text</span> (a text copied from a result file), (b) every
    piece of visible text outside those elements, with the tags it sits in, (c) scripts, links and ids."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.numbers, self.quotes, self.texts = [], [], [], []
        self.scripts, self.external, self.ids = [], [], set()
        self._number = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.add(a["id"])
        for key in ("src", "href"):
            if re.match(r"(?i)^(https?:)?//", a.get(key) or ""):
                self.external.append((tag, a[key]))
        if tag == "script":
            self.scripts.append(a)
        if tag in VOID_TAGS:
            return
        self.stack.append(tag)
        kinds = {"n", "t"} & set((a.get("class") or "").split())
        if tag == "span" and kinds and self._number is None:
            self._number = {"kind": "n" if "n" in kinds else "t", "src": a.get("data-src"),
                            "ptr": a.get("data-ptr"), "fmt": a.get("data-fmt") or "", "text": "",
                            "depth": len(self.stack)}

    def handle_endtag(self, tag):
        if tag in VOID_TAGS or tag not in self.stack:
            return
        while self.stack:
            top = self.stack.pop()
            if self._number is not None and len(self.stack) < self._number["depth"]:
                (self.numbers if self._number["kind"] == "n" else self.quotes).append(self._number)
                self._number = None
            if top == tag:
                break

    def handle_data(self, data):
        if self._number is not None:
            self._number["text"] += data
        elif not ({"script", "style"} & set(self.stack)):
            self.texts.append((tuple(self.stack), data))


def read_page(path):
    reader = PageReader()
    reader.feed(Path(path).read_text(encoding="utf-8"))
    reader.close()
    return reader


def check_page(path, project_root=ROOT):
    """The tests' own check of the rule "every number in the page is found in a result file named beside it".
    Returns (numbers, problems)."""
    page = read_page(path)
    problems = []
    cache = {}
    for n in page.numbers:
        if not n["src"] or n["ptr"] is None:
            problems.append(("number without a source", n["text"]))
            continue
        src = Path(project_root) / n["src"]
        if os.path.isabs(n["src"]) or ".." in Path(n["src"]).parts or not src.is_file():
            problems.append(("source file not found", n["src"]))
            continue
        try:
            doc = cache.setdefault(str(src), read_source(src))
            want = format_number(resolve_pointer(doc, n["ptr"]), n["fmt"])
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            problems.append(("pointer or format", n["src"], n["ptr"], repr(exc)))
            continue
        if n["text"].strip() != want:
            problems.append(("text differs from the file", n["src"], n["ptr"], n["text"], want))
    for q in page.quotes:
        try:
            if not q["src"] or os.path.isabs(q["src"]) or ".." in Path(q["src"]).parts:
                raise ValueError("no source, or a path that leaves the project")
            src = Path(project_root) / q["src"]
            want = resolve_pointer(cache.setdefault(str(src), read_source(src)), q["ptr"] or "")
        except (KeyError, IndexError, ValueError, TypeError, OSError) as exc:
            problems.append(("quoted text without a readable source", q["src"], q["ptr"], repr(exc)))
            continue
        if not isinstance(want, str) or q["text"] != want:
            problems.append(("quoted text differs from the file", q["src"], q["ptr"], q["text"][:60]))
    for stack, text in page.texts:
        if not re.search(r"\d", text):
            continue
        if DECIMAL_TEXT.search(text) and "code" not in stack and "a" not in stack:
            problems.append(("decimal number outside a number element", text.strip()[:80]))
        elif not (ID_TAGS & set(stack)) and not _only_identifier_digits(text):
            problems.append(("digits outside a number element or an identifier", text.strip()[:80]))
    return page, problems


def _only_identifier_digits(text):
    """Digits glued to letters are names (2x2, E2, sha256, H0_dryrun); a free-standing integer is a number."""
    return not re.search(r"(?<![A-Za-z0-9_.\-/])\d+(?![A-Za-z0-9_\-/])", text)


HOME_PREFIX = os.sep + "home" + os.sep          # a home-folder path of any machine: never in a written file

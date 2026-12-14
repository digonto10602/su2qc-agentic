"""Stage 13: the page of a run (docs/METHODS.md section 19).  Standard library only.

``write(report_path, out_path, project_root=...)`` turns a ``report.json`` of ``engine.pipeline.run`` into one HTML file
(inline style and script, nothing loaded from anywhere).  The rule of the page:

* a number is written only as ``<span class="n" data-src="F" data-ptr="P" [data-fmt="f"]>T</span>`` where ``F`` is a JSON
  or JSON-lines file of the project (path relative to the project folder), ``P`` an RFC 6901 pointer into it and ``T`` the
  value found there: ``str`` of a whole number, ``repr`` of a decimal number, ``format(value, f)`` when a format is stated
  (``.1e`` .. ``.19g``; ``.0f`` would hide digits and is refused);
* a text copied from a file is ``<span class="t" data-src data-ptr>`` and equals it; a true/false value is
  ``<span class="b" ...>true</span>``;
* nowhere else does the page hold a decimal number or a free-standing whole number (names in ``code``, links,
  headings, table headers, summaries and ``<time>`` are not numbers); the explanations are prose without numbers.

``verify`` re-reads every source of a page and reports each place where the rule is broken, with a reader of its own.
The same report always gives the same bytes: no clock, no random value, no path of this machine.

``finish(report_path, project_root=...)`` is what the pipeline calls once ``report.json`` is on disk: it writes
``report.html`` beside it, verifies it, and raises ``PageError`` (removing the page) when the verdict is not ``ok``.
``handler_stage13`` only announces the page: the page is made from the finished report, which does not exist yet while
the stages run.
"""
import hashlib
import html
import html.parser
import json
import os
import re

from .. import guards

SKQD = "su2qc-skqd"
PAGE_NAME = "report.html"
FORMAT = re.compile(r"^\.(?:[1-9]|1\d)[efg]$")                 # 1 to 19 digits; ".0f" would hide every digit
DECIMAL = re.compile(r"\d\.\d|\d[eE][+-]?\d|\d\s*%")
NAME_TAGS = {"code", "a", "th", "h1", "h2", "h3", "h4", "summary", "title", "time"}
VOID_TAGS = {"meta", "link", "br", "hr", "img", "input", "col", "wbr", "source", "track", "area", "base", "embed"}
LOADING_TAGS = {"link", "img", "iframe", "object", "embed", "source", "track", "audio", "video"}
HOME = os.sep + "home" + os.sep
LOCAL_PLACE = re.compile(r"(?<![\w.])/(?:tmp|usr|var|opt|mnt|media|srv|root|etc|Users|nix|proc|dev|run)/")
MAX_LEAVES = 80                                  # values shown per stage in the generic listing (the rest is in the file)
MAX_ITEMS = 40                                   # entries of one list or table shown

STAGE_TEXT = {
    0: ("Survey of the request",
        "This stage reads the request and asks the coverage table how far the stored results reach for it. "
        "It decides which later stages can run at all and says in words why the run would stop."),
    1: ("Choice of the encoding",
        "This stage compares the stored encodings of the gauge-field links and reports which one the results "
        "recommend. The recommendation is read from stored files and is not computed again here."),
    2: ("Families of circuits",
        "This stage lists the stored families of circuits that belong to the request and checks them against the "
        "stored index files."),
    3: ("Circuits",
        "This stage checks the stored circuits of the chosen family against their recorded hashes and gate counts."),
    4: ("Model search",
        "This stage is optional. It searches among alternative models and is skipped unless the request asks for it."),
    5: ("Counts",
        "This stage reads the stored measurement counts that belong to the circuits and checks them against their "
        "recorded sizes."),
    6: ("Small checks",
        "This stage replays the small registered checks of the case in a scratch copy and compares each output with "
        "the stored file."),
    7: ("Long jobs",
        "This stage prepares the job files of the long registered computations. A job file is plain text and is "
        "never submitted from here."),
    8: ("Vendor circuits",
        "This stage checks every stored circuit file of the hardware vendor against its hash. It then compiles a "
        "selection of the step circuits again in a scratch copy and asks whether the same compiler settings give the "
        "same circuits. The selection is named below."),
    9: ("Noise numbers",
        "This stage freezes the dated noise numbers of the vendor into one file of the run. Sources that were not "
        "read directly are named in their own list below."),
    10: ("Noisy simulation",
         "This stage draws a small seeded sample from the noisy simulator in three calls: one whole call and its two "
         "halves. It checks that the whole equals the halves added together and that the settings are the stored "
         "ones. It does not compare the counts with the stored sample."),
    11: ("Hardware dry run",
         "This stage writes the package that the owner would submit and asks the guard whether a valid signature "
         "exists. Nothing is submitted and no device is contacted."),
    12: ("Analysis of the stored counts",
         "This stage runs the analysis scripts again on the stored device counts and compares the outcome with the "
         "stored result files. The counts are the stored ones of the earlier device run, not a new run."),
    13: ("This page",
         "This stage writes this page from the report of the run. Every number on it is copied from a file named "
         "beside it and re-read by a checker."),
}


class PageError(Exception):
    """The page cannot be written, or it fails its own verification."""


# ------------------------------------------------------------------------------------------------- number rules
def format_number(value, fmt=""):
    """The text a page must show for a JSON number: whole numbers as they are, decimal numbers by ``repr``, or the
    stated format (``ValueError`` for a value that is not a number or a format that is not allowed)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"not a number: {value!r}")
    if not fmt:
        return repr(value) if isinstance(value, float) else str(value)
    if not FORMAT.match(fmt):
        raise ValueError(f"format {fmt!r} is not allowed")
    return format(value, fmt)


def resolve_pointer(document, pointer):
    """RFC 6901 pointer into parsed JSON; a JSON-lines file is the list of its lines."""
    if pointer == "":
        return document
    if not pointer.startswith("/"):
        raise ValueError(f"not a JSON Pointer: {pointer!r}")
    node = document
    for raw in pointer.split("/")[1:]:
        key = raw.replace("~1", "/").replace("~0", "~")
        node = node[int(key)] if isinstance(node, list) else node[key]
    return node


def token(key):
    """One reference token of a JSON Pointer."""
    return str(key).replace("~", "~0").replace("/", "~1")


def pointer(*keys):
    return "".join("/" + token(k) for k in keys)


def read_source(path):
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    if str(path).endswith(".jsonl"):
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    return json.loads(text)


def _inside(path, root):
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root + os.sep)


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------------------------------------------- the writer
class _Writer:
    def __init__(self, project_root, report_rel, report):
        self.root = project_root
        self.report_rel = report_rel
        self.report = report
        self.docs = {report_rel: report}
        self.sources = set()
        self.n_numbers = 0
        self.parts = []

    # -- documents and elements
    def doc(self, src):
        if src not in self.docs:
            path = os.path.join(self.root, *src.split("/"))
            try:
                self.docs[src] = read_source(path)
            except (OSError, ValueError) as exc:
                raise PageError(f"page: cannot read the source {src}: {exc}") from exc
        return self.docs[src]

    def local(self, text):
        """A text that names a place of this machine outside the project is never shown."""
        if HOME in text or LOCAL_PLACE.search(text):
            return True
        if self.relative(text) is not None:
            return False
        return self.root in text

    def relative(self, text):
        """Project-relative form of an absolute path inside the project (the whole text), else ``None``."""
        if not text.startswith(self.root + os.sep) or "\n" in text or " " in text:
            return None
        return os.path.relpath(text, self.root).replace(os.sep, "/")

    def attrs(self, src, ptr, fmt=""):
        self.sources.add(src)
        extra = f' data-fmt="{html.escape(fmt, quote=True)}"' if fmt else ""
        return f'data-src="{html.escape(src, quote=True)}" data-ptr="{html.escape(ptr, quote=True)}"{extra}'

    def num(self, src, ptr, fmt=""):
        value = resolve_pointer(self.doc(src), ptr)
        self.n_numbers += 1
        return f'<span class="n" {self.attrs(src, ptr, fmt)}>{html.escape(format_number(value, fmt))}</span>'

    def text(self, src, ptr):
        value = resolve_pointer(self.doc(src), ptr)
        if not isinstance(value, str):
            raise PageError(f"page: {src} {ptr} is not a text")
        if self.local(value):
            return "<em>a place on this machine outside the project, not shown</em>"
        shown = self.relative(value)
        if shown is not None:
            return f"<code>{html.escape(shown)}</code>"
        return f'<span class="t" {self.attrs(src, ptr)}>{html.escape(value)}</span>'

    def flag(self, src, ptr):
        value = resolve_pointer(self.doc(src), ptr)
        return f'<span class="b" {self.attrs(src, ptr)}>{"true" if value is True else "false"}</span>'

    def value(self, src, ptr):
        """Any scalar of a document, as the element the rule asks for."""
        value = resolve_pointer(self.doc(src), ptr)
        if value is None:
            return "<em>none</em>"
        if isinstance(value, bool):
            return self.flag(src, ptr)
        if isinstance(value, (int, float)):
            return self.num(src, ptr)
        if isinstance(value, str):
            return self.text(src, ptr)
        raise PageError(f"page: {src} {ptr} is not a scalar")

    def name(self, key):
        shown = str(key)
        if self.local(shown):
            shown = "(path outside the project)"
        return f"<code>{html.escape(shown)}</code>"

    # -- a nested value as tables, within a budget
    def listing(self, src, base, budget):
        """The value at ``base`` of ``src``: scalars as elements, objects as tables, lists as ordered lists."""
        value = resolve_pointer(self.doc(src), base)
        if budget["left"] <= 0:
            return "<em>the rest is in the file</em>"
        if isinstance(value, dict):
            rows = []
            for i, key in enumerate(value):
                if i >= MAX_ITEMS or budget["left"] <= 0:
                    rows.append("<tr><td colspan=\"2\"><em>the rest is in the file</em></td></tr>")
                    break
                rows.append(f"<tr><th scope=\"row\">{self.name(key)}</th>"
                            f"<td>{self.listing(src, base + '/' + token(key), budget)}</td></tr>")
            if not rows:
                return "<em>empty</em>"
            return "<table><tbody>" + "".join(rows) + "</tbody></table>"
        if isinstance(value, list):
            items = []
            for i in range(len(value)):
                if i >= MAX_ITEMS or budget["left"] <= 0:
                    items.append("<li><em>the rest is in the file</em></li>")
                    break
                items.append(f"<li>{self.listing(src, base + '/' + str(i), budget)}</li>")
            if not items:
                return "<em>empty</em>"
            return "<ol>" + "".join(items) + "</ol>"
        budget["left"] -= 1
        return self.value(src, base)

    # -- the document
    def stage_extras(self, i, stage):
        """Stage-specific parts: what the run is about to show beyond the generic listing."""
        n, result = stage["stage"], stage.get("result")
        base = f"/stages/{i}/result"
        rep = self.report_rel
        out = []
        if n == 9 and isinstance(result, dict) and result.get("path"):
            out.append(self.noise_section(result))
        if n == 11 and isinstance(result, dict):
            if "status_text" in result:
                out.append(f"<p>Package state: {self.text(rep, base + '/status_text')}</p>")
        if n == 8 and isinstance(result, dict) and isinstance(result.get("selection"), dict):
            sel = base + "/selection"
            out.append(f"<p>Circuits compiled again: rule {self.text(rep, sel + '/rule')}, "
                       f"{self.num(rep, sel + '/n_selected')} of {self.num(rep, sel + '/n_available')} "
                       f"step circuits.</p>")
        if n == 10 and isinstance(result, dict) and isinstance(result.get("sample"), dict) \
                and "shots" in result["sample"]:
            out.append(f"<p>Call size of the sample: {self.num(rep, base + '/sample/shots')} shots.</p>")
        if n == 12 and isinstance(result, dict):
            out.append(self.headline_table(i, result))
        return "".join(out)

    def headline_table(self, i, result):
        rep = self.report_rel
        rows = []
        for j, head in enumerate(result.get("headlines") or []):
            hbase = f"/stages/{i}/result/headlines/{j}"
            src = f"work/{SKQD}/{head['file']}"
            rows.append(f"<tr><td>{self.text(rep, hbase + '/label')}</td>"
                        f"<td><code>{html.escape(head['file'])}</code> <code>{html.escape(head['pointer'])}</code></td>"
                        f"<td>{self.num(src, head['pointer'])}</td></tr>")
        if not rows:
            return ""
        return ("<p>Headline numbers of the analysis. Each value is read from the stored result file named beside "
                "it.</p><table class=\"sortable\"><thead><tr><th>Quantity</th><th>Where</th><th>Value</th></tr></thead>"
                "<tbody>" + "".join(rows) + "</tbody></table>")

    def noise_section(self, result):
        """Amendment A1: the sources of the frozen noise file that were not read directly."""
        path = result["path"]
        src = self.relative(path) if os.path.isabs(path) else path.replace(os.sep, "/")
        if src is None:
            raise PageError(f"page: the noise file {path} is outside the project")
        noise = self.doc(src)
        digest = result.get("sha256")
        with open(os.path.join(self.root, *src.split("/")), "rb") as handle:
            stored = _sha256(handle.read())
        if digest and stored != digest:
            raise PageError(f"page: the noise file {src} does not have the hash the report records")
        listed = noise.get("not_fetched")
        if not isinstance(listed, list):
            return "<p>The noise file of this run does not list sources that were not read directly.</p>"
        out = ["<p>Date of the noise numbers: " + self.text(src, "/date") + "</p>"]
        if not listed:
            out.append("<p>Every source of the noise file was read directly.</p>")
            return "".join(out)
        rows = []
        for k, key in enumerate(listed):
            accessed = pointer("sources", key, "accessed")
            rows.append(f"<tr><td>{self.text(src, '/not_fetched/' + str(k))}</td><td>{self.text(src, accessed)}</td></tr>")
        out.append("<p>These sources were not read directly. The page names each one and quotes what the noise file "
                   "says about how it was reached.</p><table class=\"sortable\"><thead><tr><th>Source</th>"
                   "<th>Accessed</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>")
        return "".join(out)

    def stage_section(self, i, stage):
        n = stage["stage"]
        rep = self.report_rel
        title, prose = STAGE_TEXT.get(n, ("Stage without a description", "This stage has no description on the page yet."))
        base = f"/stages/{i}"
        body = [f"<p>{html.escape(prose)}</p>",
                f"<p>Status {self.text(rep, base + '/status')}. Reason: {self.text(rep, base + '/why')}</p>",
                self.stage_extras(i, stage)]
        if stage.get("result") is not None:
            budget = {"left": MAX_LEAVES}
            body.append("<details><summary>All fields of the result</summary>"
                        + self.listing(rep, base + "/result", budget) + "</details>")
        return (f'<details id="stage-{n}"><summary>Stage {self.num(rep, base + "/stage")}: {html.escape(title)}'
                f"</summary>{''.join(body)}</details>")

    def render(self):
        rep, report = self.report_rel, self.report
        stages = report.get("stages") or []
        overview = []
        for i, stage in enumerate(stages):
            base = f"/stages/{i}"
            overview.append(f"<tr><td>{self.num(rep, base + '/stage')}</td><td>{self.text(rep, base + '/status')}</td>"
                            f"<td>{self.text(rep, base + '/why')}</td></tr>")
        furthest = self.value(rep, "/furthest_stage_done")
        head = [
            "<h1>Run report</h1>",
            "<p>This page is made from the report of one run. Every number on it sits in a marked element that names "
            "the file and the position the value was read from, and a checker re-reads each of them. Text that is "
            "copied from a file is marked the same way. Nothing here was typed in by hand.</p>",
            f"<p>Answer: {self.text(rep, '/answer')}</p>",
            f"<p>Why the run ended: {self.text(rep, '/stopped_because')}</p>",
            f"<p>Furthest stage done: {furthest}. Request covered: {self.flag(rep, '/covered')}. "
            f"Partial run: {self.flag(rep, '/partial')}.</p>",
        ]
        checks = report.get("checks")
        if isinstance(checks, dict) and "rebuild" in checks and "sim_shots" in checks:
            head.append("<p>Two options of the run say how much the costly checks do. Rule for the circuits compiled "
                        f"again in stage eight: {self.text(rep, '/checks/rebuild')}. Call size of the simulator "
                        f"sample in stage ten: {self.num(rep, '/checks/sim_shots')} shots. The default compiles two "
                        "circuits again; asking for the rule all compiles every step circuit again.</p>")
        prepared = report.get("prepared_not_run") or []
        if prepared:
            head.append("<p>Stages prepared but not run: "
                        + ", ".join(self.num(rep, f"/prepared_not_run/{j}") for j in range(len(prepared)))
                        + ". The later stages used stored results, not a new device run.</p>")
        request = ("<details open id=\"request\"><summary>Request</summary>"
                   + self.listing(rep, "/request", {"left": MAX_LEAVES}) + "</details>")
        table = ("<h2>Stages</h2><p>Click a column header to sort. Type in the box to filter the rows.</p>"
                 "<input type=\"search\" id=\"filter\" placeholder=\"filter rows\">"
                 "<table class=\"sortable\" id=\"overview\"><thead><tr><th>Stage</th><th>Status</th><th>Reason</th>"
                 "</tr></thead><tbody>" + "".join(overview) + "</tbody></table>")
        sections = "".join(self.stage_section(i, s) for i, s in enumerate(stages))
        body = "".join(head) + request + table + "<h2>Details</h2>" + sections
        return ("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\"><title>Run report</title>"
                f"<style>{STYLE}</style></head><body>{body}<script>{SCRIPT}</script></body></html>\n")


STYLE = ("body{font-family:sans-serif;max-width:60em;margin:1em auto;padding:0 1em}"
         "table{border-collapse:collapse;margin:.5em 0}th,td{border:1px solid #bbb;padding:.2em .5em;text-align:left;"
         "vertical-align:top}th{background:#eee;cursor:pointer}details{margin:.6em 0;border:1px solid #ccc;"
         "padding:.3em .6em}summary{font-weight:bold;cursor:pointer}span.n{font-family:monospace}"
         "span.t{background:#f6f6f0}span.b{font-family:monospace}")

SCRIPT = (
    "(function(){var tables=document.querySelectorAll('table.sortable');"
    "function key(row,col){var t=row.cells[col].textContent.trim();var v=Number(t);"
    "return t!==''&&!isNaN(v)?v:t;}"
    "tables.forEach(function(table){var heads=table.tHead.rows[0].cells;"
    "Array.prototype.forEach.call(heads,function(head,col){head.addEventListener('click',function(){"
    "var body=table.tBodies[0];var rows=Array.prototype.slice.call(body.rows);"
    "var up=head.getAttribute('data-order')!=='up';"
    "rows.sort(function(a,b){var x=key(a,col),y=key(b,col);"
    "if(x<y){return up?-1:1;}if(x>y){return up?1:-1;}return 0;});"
    "rows.forEach(function(r){body.appendChild(r);});"
    "Array.prototype.forEach.call(heads,function(h){h.removeAttribute('data-order');});"
    "head.setAttribute('data-order',up?'up':'down');});});});"
    "var box=document.getElementById('filter');if(box){box.addEventListener('input',function(){"
    "var needle=box.value.toLowerCase();var table=document.getElementById('overview');"
    "Array.prototype.forEach.call(table.tBodies[0].rows,function(r){"
    "r.style.display=r.textContent.toLowerCase().indexOf(needle)>=0?'':'none';});});}})();")


def write(report_path, out_path, *, project_root):
    """Write the page of the run whose ``report.json`` is ``report_path`` to ``out_path``.  The report may be one of a
    run that ended before stage 13.  Returns ``{"path", "sha256", "n_numbers", "sources"}``."""
    root = os.path.abspath(str(project_root))
    report_abs = os.path.abspath(str(report_path))
    report_rel = os.path.relpath(report_abs, root)
    if report_rel.startswith(".."):
        raise PageError(f"page: the report {report_path} is outside the project")
    try:
        report = read_source(report_abs)
    except (OSError, ValueError) as exc:
        raise PageError(f"page: cannot read the report {report_path}: {exc}") from exc
    if not isinstance(report, dict) or not isinstance(report.get("stages"), list):
        raise PageError("page: the report has no list of stages")
    writer = _Writer(root, report_rel.replace(os.sep, "/"), report)
    try:
        text = writer.render()
    except (KeyError, IndexError, ValueError, TypeError) as exc:
        raise PageError(f"page: the report does not have the shape the page needs: {exc!r}") from exc
    data = text.encode("utf-8")
    guards.check_write(str(out_path), root)
    out = os.path.abspath(str(out_path))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    temporary = out + ".part"
    with open(temporary, "wb") as handle:
        handle.write(data)
    os.replace(temporary, out)
    return {"path": out, "sha256": _sha256(data), "n_numbers": writer.n_numbers, "sources": sorted(writer.sources)}


# ------------------------------------------------------------------------------------------------- the verifier
class _Reader(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.marked, self.texts, self.style, self.problems = [], [], [], [], []
        self._open = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        for key in ("src", "href", "action", "poster", "data"):
            value = a.get(key) or ""
            if re.match(r"(?i)^([a-z][a-z0-9+.-]*:|//)", value) and not value.lower().startswith("mailto:"):
                self.problems.append(f"something is loaded or linked from outside: <{tag} {key}={value[:60]!r}>")
        if tag in LOADING_TAGS and (tag != "link" or a.get("rel", "").lower() != "icon") or (
                tag == "script" and a.get("src")):
            self.problems.append(f"the page loads something: <{tag}>")
        if tag in VOID_TAGS:
            return
        self.stack.append(tag)
        classes = set((a.get("class") or "").split())
        kinds = classes & {"n", "t", "b"}
        if tag == "span" and kinds and self._open is None:
            kind = "n" if "n" in kinds else "t" if "t" in kinds else "b"
            self._open = {"kind": kind, "src": a.get("data-src"), "ptr": a.get("data-ptr"),
                          "fmt": a.get("data-fmt") or "", "text": "", "depth": len(self.stack)}

    def handle_endtag(self, tag):
        if tag in VOID_TAGS or tag not in self.stack:
            return
        while self.stack:
            top = self.stack.pop()
            if self._open is not None and len(self.stack) < self._open["depth"]:
                self.marked.append(self._open)
                self._open = None
            if top == tag:
                break

    def handle_data(self, data):
        if self._open is not None:
            self._open["text"] += data
        elif "style" in self.stack:
            self.style.append(data)
        elif "script" not in self.stack:
            self.texts.append((tuple(self.stack), data))


def verify(page_path, *, project_root):
    """Re-read every source of a page.  Returns ``{"ok", "n_numbers", "problems"}``; ``problems`` is a list of texts and
    ``ok`` is true only when it is empty."""
    root = os.path.abspath(str(project_root))
    try:
        with open(page_path, encoding="utf-8") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError) as exc:
        return {"ok": False, "n_numbers": 0, "problems": [f"cannot read the page: {exc}"]}
    reader = _Reader()
    reader.feed(text)
    reader.close()
    problems = list(reader.problems)
    style = "".join(reader.style)
    if re.search(r"(?i)@import|url\(", style) or re.search(r"(?i)@import", text.split("<script", 1)[0]):
        problems.append("the style loads something with @import or url()")
    cache = {}

    def source(item):
        src = item["src"]
        if not src or item["ptr"] is None:
            raise ValueError("no source or pointer")
        if os.path.isabs(src) or ".." in src.replace("\\", "/").split("/"):
            raise ValueError(f"source path leaves the project: {src}")
        path = os.path.join(root, *src.split("/"))
        if not os.path.isfile(path) or not _inside(path, root):
            raise ValueError(f"source file not found in the project: {src}")
        if path not in cache:
            cache[path] = read_source(path)
        return cache[path]

    n_numbers = 0
    for item in reader.marked:
        label = (item["src"], item["ptr"])
        try:
            value = resolve_pointer(source(item), item["ptr"])
            if item["kind"] == "n":
                n_numbers += 1
                want = format_number(value, item["fmt"])
                shown = item["text"].strip()
            elif item["kind"] == "t":
                if not isinstance(value, str):
                    raise ValueError("the file holds no text there")
                want, shown = value, item["text"]
            else:
                if not isinstance(value, bool):
                    raise ValueError("the file holds no true/false value there")
                want, shown = ("true" if value else "false"), item["text"].strip()
        except (OSError, KeyError, IndexError, ValueError, TypeError) as exc:
            problems.append(f"{item['kind']} element {label}: {exc}")
            continue
        if shown != want:
            problems.append(f"{item['kind']} element {label}: the page shows {shown[:60]!r}, the file has {want[:60]!r}")
    for stack, data in reader.texts:
        if not re.search(r"\d", data):
            continue
        if DECIMAL.search(data) and "code" not in stack and "a" not in stack:
            problems.append(f"a decimal number outside a number element: {data.strip()[:60]!r}")
        elif not (NAME_TAGS & set(stack)) and re.search(r"(?<![A-Za-z0-9_.\-/])\d+(?![A-Za-z0-9_\-/])", data):
            problems.append(f"a whole number outside a number element: {data.strip()[:60]!r}")
    return {"ok": not problems, "n_numbers": n_numbers, "problems": problems}


def finish(report_path, *, project_root):
    """Write ``report.html`` beside ``report_path``, verify it, and return ``write``'s dictionary plus ``"verified"``.
    A page that fails verification is removed and ``PageError`` is raised (it is never reported as done)."""
    out_path = os.path.join(os.path.dirname(os.path.abspath(str(report_path))), PAGE_NAME)
    made = write(report_path, out_path, project_root=project_root)
    verdict = verify(out_path, project_root=project_root)
    if not verdict["ok"] or verdict["n_numbers"] != made["n_numbers"]:
        os.remove(out_path)
        raise PageError("page: the written page fails its verification: " + "; ".join(verdict["problems"][:5]))
    made["verified"] = True
    return made


# ------------------------------------------------------------------------------------------------- the stage
def handler_stage13(context):
    """Pipeline handler of stage 13.  The page is made from the finished ``report.json``, so this handler announces it
    (``result.path``); the pipeline calls ``finish`` once the report is written and records the hash of the page."""
    path = os.path.join(context["run_dir"], PAGE_NAME)
    return {"status": "DONE", "result": {"path": path, "written_after": "report.json"},
            "why": "the page report.html is written beside report.json once the report is complete, then verified"}

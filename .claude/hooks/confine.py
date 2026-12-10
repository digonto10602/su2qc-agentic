#!/usr/bin/env python3
"""PreToolUse hook: confine every write to the su2qc-agentic project folder.

Kickoff rule 1 (prompts/000-kickoff.md): write only inside ~/Projects/su2qc-agentic.
This hook denies
  * Edit / Write / MultiEdit / NotebookEdit on any path outside the project;
  * Bash commands that would write outside the project: output redirections,
    file-writing programs (cp, mv, rm, mkdir, touch, tee, sed -i, dd of=, ...),
    state-changing git commands run against an outside repository,
    package installs into environments outside the project,
    and inline interpreter code (python -c, heredocs, bash -c) that mentions
    an outside path together with a write operation.
Read-only git on outside repositories must set GIT_OPTIONAL_LOCKS=0 (kickoff rule 2).

It FAILS CLOSED: if the hook itself errors on a Bash command or a file path,
the call is denied with the error text, so a bug can never silently allow a write.

Known limit (stated, not hidden): a script file run by an interpreter
(e.g. `python3 work/x.py`) is not inspected; what that script writes is
governed by the conductor's own guards, not by this hook.
"""
import json
import os
import re
import shlex
import sys

PROJECT = os.path.realpath(
    os.environ.get("CLAUDE_PROJECT_DIR")
    or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
HOME = os.path.expanduser("~")
# Device files that are safe redirection targets.
SAFE_TARGETS = {"/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty"}

TAG = "[su2qc-agentic confine] "


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": TAG + reason}}))
    sys.exit(0)


# ---------------------------------------------------------------- paths
UNRESOLVED = object()


def expand(path, cwd, env):
    """Expand ~ and known variables; return an absolute normalised path,
    or UNRESOLVED if the path contains a variable or substitution we cannot know."""
    p = path.strip().strip("'\"")
    if p.startswith("~"):
        p = HOME + p[1:] if (p == "~" or p.startswith("~/")) else p
        if p.startswith("~"):  # ~otheruser
            return UNRESOLVED

    def sub(m):
        name = m.group(1) or m.group(2)
        if name in env:
            return env[name]
        raise KeyError(name)

    try:
        p = re.sub(r"\$\{(\w+)\}|\$(\w+)", sub, p)
    except KeyError:
        return UNRESOLVED
    if "$(" in p or "`" in p:
        return UNRESOLVED
    # Glob characters: judge by the literal directory prefix.
    m = re.search(r"[*?\[]", p)
    if m:
        p = p[: m.start()]
        if not p:
            p = "."
    ab = p if os.path.isabs(p) else os.path.join(cwd, p)
    ab = os.path.normpath(ab)
    # Resolve symlinks of the longest existing prefix (a link inside the
    # project may point outside it).
    head, tail = ab, []
    while head and not os.path.exists(head) and head != "/":
        head, t = os.path.split(head)
        tail.append(t)
    real = os.path.realpath(head) if head else head
    return os.path.normpath(os.path.join(real, *reversed(tail))) if tail else real


def inside(ab):
    return ab is not UNRESOLVED and (ab == PROJECT or ab.startswith(PROJECT + os.sep))


def outside_write_target(path, cwd, env):
    """True if writing `path` would touch something outside the project."""
    ab = expand(path, cwd, env)
    if ab is UNRESOLVED:
        return True
    if ab in SAFE_TARGETS or ab.startswith("/dev/fd/") or ab.startswith("/proc/self/fd/"):
        return False
    return not inside(ab)


# ---------------------------------------------------------------- file tools
def check_file_tool(ti, cwd):
    path = ti.get("file_path") or ti.get("notebook_path") or ti.get("path")
    if not path:
        return
    if outside_write_target(path, cwd, dict(os.environ)):
        deny(f"Write outside the project is forbidden: {path}. "
             f"Only {PROJECT} may be written (kickoff rule 1).")


# ---------------------------------------------------------------- cores (config/resources.json)
def parse_cpu_list(text):
    cores = set()
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        step = 1
        if ":" in part:
            part, st = part.split(":", 1)
            step = int(st)
        if "-" in part:
            a, b = part.split("-", 1)
            cores.update(range(int(a), int(b) + 1, step))
        else:
            cores.add(int(part))
    return cores


def allowed_cores():
    """Cores this project may use: config/resources.json 'cores' minus 'forbidden_cores' (always 18, 19)."""
    with open(os.path.join(PROJECT, "config", "resources.json")) as f:
        cfg = json.load(f)
    forbidden = set(cfg.get("forbidden_cores", [])) | {18, 19}
    return parse_cpu_list(cfg["cores"]) - forbidden, cfg["cores"]


def check_cores(cores, what):
    ok, text = allowed_cores()
    bad = sorted(set(cores) - ok)
    if bad:
        deny(f"{what} uses cores {bad}, outside this project's share ({text}, never 18-19). "
             "The share is agreed with the other Claude sessions in config/resources.json; "
             f"use `taskset -c {text}`.")


def check_taskset(args, cwd, env):
    """taskset [-a] [-p] [-c] LIST|MASK [cmd ... | pid]"""
    i, as_list, pid_mode = 0, False, False
    while i < len(args) and args[i].startswith("-"):
        a = args[i]
        if a in ("--cpu-list",):
            as_list = True
        elif a == "--pid":
            pid_mode = True
        elif a in ("--all-tasks",):
            pass
        elif not a.startswith("--"):
            as_list = as_list or "c" in a
            pid_mode = pid_mode or "p" in a
        i += 1
    rest = args[i:]
    if pid_mode and len(rest) < 2:
        return  # query only
    if not rest:
        return
    spec = rest[0]
    if as_list:
        cores = parse_cpu_list(spec)
    else:
        m = int(spec, 16)
        cores = {k for k in range(m.bit_length()) if m >> k & 1}
    check_cores(cores, "taskset")
    if not pid_mode and len(rest) > 1:
        check_segment(shlex.join(rest[1:]), cwd, env)


# ---------------------------------------------------------------- bash
WRITE_DEST = {"cp", "mv", "rsync", "install", "ln", "scp"}      # last path arg (or -t DIR)
WRITE_ALL = {"rm", "rmdir", "mkdir", "touch", "truncate", "chmod", "chown", "chgrp",
             "unlink", "shred", "tee", "patch", "setfacl", "chattr", "mkfifo", "mknod"}
INTERP = {"python", "python3", "perl", "ruby", "node", "Rscript", "julia"}
SHELLS = {"bash", "sh", "zsh", "dash"}
SHELL_KEYWORDS = {"do", "then", "else", "elif", "if", "while", "until", "!", "{", "(", "time"}
PREFIX_CMDS = {"sudo", "env", "command", "nice", "time", "nohup", "timeout",
               "ionice", "stdbuf", "exec", "builtin"}
# Options of prefix commands that take a separate value (e.g. `nice -n 10`, `stdbuf -o L`).
PREFIX_OPT_VALUE = {"nice": {"-n", "--adjustment"}, "ionice": {"-c", "-n", "-p", "-P", "-u", "--class", "--classdata"},
                    "timeout": {"-s", "-k", "--signal", "--kill-after"}, "stdbuf": {"-i", "-o", "-e"},
                    "env": {"-u", "-C", "-S", "--unset", "--chdir", "--split-string"}, "sudo": {"-u", "-g", "-C"}}
GIT_READONLY = {"status", "log", "show", "diff", "rev-parse", "ls-files", "ls-tree",
                "describe", "cat-file", "blame", "shortlog", "rev-list", "grep",
                "for-each-ref", "show-ref", "name-rev", "merge-base", "help", "version",
                "count-objects", "check-ignore", "var", "whatchanged", "--version", "-h", "--help"}
WRITE_WORDS = re.compile(
    r"open\([^)]*['\"][wax+]|\.write_(text|bytes)\(|\.(mkdir|touch|unlink|rmdir|rename|replace|"
    r"symlink_to|hardlink_to|chmod)\(|os\.(remove|unlink|rmdir|removedirs|makedirs|mkdir|rename|"
    r"replace|symlink|link|chmod|chown|truncate)\(|shutil\.|savez?|to_csv|to_json|to_hdf|dump\(|"
    r"\bwrite\(|\bprint\([^)]*file=|subprocess|os\.system|unlink\b|>\s*[^&=\s]")
ABS_PATH = re.compile(r"""(?<![\w.])(~(?=/)[^\s'"`;|&<>(),]*|/[^\s'"`;|&<>(),]+)""")
GLOBAL_PKG = re.compile(r"\b(pip3?|uv\s+pip|conda|mamba|micromamba|npm|pnpm|yarn|apt|apt-get|pacman|yay|paru|brew|cargo|gem)\b")


def strip_heredocs(cmd):
    """Return (command without heredoc bodies, list of (opening line, body))."""
    bodies = []
    out_lines, lines = [], cmd.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        out_lines.append(line)
        tags = re.findall(r"<<-?\s*['\"]?(\w+)['\"]?", line)
        i += 1
        for tag in tags:
            body = []
            while i < len(lines) and lines[i].strip() != tag:
                body.append(lines[i])
                i += 1
            i += 1  # skip terminator
            bodies.append((line, "\n".join(body)))
    return "\n".join(out_lines), bodies


def split_segments(cmd):
    """Split a shell command into simple commands on ; && || | & newlines,
    respecting quotes. Command substitutions are returned as extra segments."""
    segs, cur, q, i = [], [], None, 0
    subs = []
    while i < len(cmd):
        c = cmd[i]
        if q:
            cur.append(c)
            if c == "\\" and q == '"' and i + 1 < len(cmd):
                cur.append(cmd[i + 1]); i += 2; continue
            if c == q:
                q = None
            elif q == '"' and cmd.startswith("$(", i):
                j = match_paren(cmd, i + 1)
                subs.append(cmd[i + 2:j]); cur.append(cmd[i + 1:j + 1]); i = j + 1; continue
            i += 1
            continue
        if c in "'\"":
            q = c; cur.append(c); i += 1; continue
        if c == "\\" and i + 1 < len(cmd):
            cur.append(cmd[i:i + 2]); i += 2; continue
        if cmd.startswith("$(", i):
            j = match_paren(cmd, i + 1)
            subs.append(cmd[i + 2:j]); cur.append(cmd[i:j + 1]); i = j + 1; continue
        if c == "`":
            j = cmd.find("`", i + 1)
            j = len(cmd) if j < 0 else j
            subs.append(cmd[i + 1:j]); cur.append(cmd[i:j + 1]); i = j + 1; continue
        if c in ";\n" or c == "|" or c == "&":
            # keep redirections like 2>&1, &> and >& inside the segment
            if c == "&" and (cmd.startswith("&>", i) or (i > 0 and cmd[i - 1] == ">")):
                cur.append(c); i += 1; continue
            segs.append("".join(cur)); cur = []
            i += 2 if cmd.startswith(("&&", "||"), i) else 1
            continue
        if c in "(){}" and not "".join(cur).strip():
            i += 1  # grouping / subshell opener at segment start
            continue
        cur.append(c)
        i += 1
    segs.append("".join(cur))
    out = [s.strip().rstrip(")}").strip() for s in segs if s.strip().strip("(){}")]
    for s in subs:
        out.extend(split_segments(s))
    return out


def match_paren(s, i):
    depth = 0
    for j in range(i, len(s)):
        if s[j] == "(":
            depth += 1
        elif s[j] == ")":
            depth -= 1
            if depth == 0:
                return j
    return len(s)


def mask_quotes(seg):
    """Replace quoted strings with a placeholder, except a quoted redirection target."""
    out, i = [], 0
    while i < len(seg):
        c = seg[i]
        if c in "'\"":
            j = i + 1
            while j < len(seg) and seg[j] != c:
                j += 2 if (c == '"' and seg[j] == "\\") else 1
            if "".join(out).rstrip().endswith(">"):
                out.append(seg[i:j + 1])
            else:
                out.append("Q" * len(seg[i:j + 1]))  # same length keeps spans aligned
            i = j + 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def redirect_targets(seg):
    """Targets of >, >>, >|, &>, &>>, N> in a segment (quoted text ignored)."""
    targets = []
    seg = mask_quotes(seg)
    for m in re.finditer(r"(?:\d*|&)>{1,2}\|?\s*(&?)\s*(\"[^\"]*\"|'[^']*'|[^\s;|&<>()]+)", seg):
        if m.group(1) == "&" or re.fullmatch(r"\d+|-", m.group(2)):
            continue  # fd duplication like 2>&1
        targets.append(m.group(2))
    return targets


REDIR_RE = re.compile(r"(?:\d*|&)>{1,2}\|?\s*&?\s*(\"[^\"]*\"|'[^']*'|[^\s;|&<>()]+)|<<<?-?\s*\S+|<\s*\S+")


def remove_redirects(seg):
    """Delete redirections, finding them in the quote-masked text so quoted '>' survives."""
    masked = mask_quotes(seg)
    if len(masked) != len(seg):
        masked = seg
    spans = [m.span() for m in REDIR_RE.finditer(masked)]
    for a, b in reversed(spans):
        seg = seg[:a] + " " + seg[b:]
    return seg


def tokens(seg):
    try:
        return shlex.split(seg, comments=False)
    except ValueError:
        return seg.split()


def check_inline_code(code, cwd, env, what):
    """Interpreter code given inline: deny if it names an outside path and writes."""
    if not WRITE_WORDS.search(code):
        return
    for p in ABS_PATH.findall(code):
        if outside_write_target(p, cwd, env):
            deny(f"{what} contains a write operation and mentions the outside path {p}. "
                 "Write only inside the project; put the code in a script file under the project if needed.")
    if re.search(r"expanduser|Path\.home\(\)|os\.environ\[.HOME|getenv\(.HOME|\bchdir\(", code):
        deny(f"{what} contains a write operation and builds a path from HOME or chdir; "
             "cannot verify it stays inside the project.")


def check_git(toks, cwd, env, envassign):
    i, gdir = 1, cwd
    while i < len(toks) and toks[i].startswith("-"):
        if toks[i] == "-C" and i + 1 < len(toks):
            d = expand(toks[i + 1], gdir, env)
            if d is UNRESOLVED:
                deny(f"git -C {toks[i+1]}: cannot resolve the directory.")
            gdir = d; i += 2; continue
        if toks[i] in ("-c", "--git-dir", "--work-tree", "--namespace") and i + 1 < len(toks):
            if toks[i] in ("--git-dir", "--work-tree"):
                d = expand(toks[i + 1], gdir, env)
                if not inside(d):
                    gdir = d if d is not UNRESOLVED else "/"
            i += 2; continue
        if toks[i].startswith(("--git-dir=", "--work-tree=")):
            d = expand(toks[i].split("=", 1)[1], gdir, env)
            if not inside(d):
                gdir = d if d is not UNRESOLVED else "/"
        i += 1
    sub = toks[i] if i < len(toks) else ""
    rest = toks[i + 1:]
    if sub == "clone":
        paths = [a for a in rest if not a.startswith("-")]
        if len(paths) < 2:
            deny("git clone must name an explicit destination directory inside the project.")
        if outside_write_target(paths[-1], gdir, env):
            deny(f"git clone destination {paths[-1]} is outside the project.")
        return
    if inside(gdir):
        return
    # repository outside the project
    readonly = sub in GIT_READONLY
    if sub == "branch":
        readonly = (not rest) or all(a in ("-a", "-r", "-v", "-vv", "--list", "--show-current", "--all")
                                     for a in rest)
    if sub == "remote":
        readonly = (not rest) or rest[0] in ("-v", "show", "get-url")
    if sub == "config":
        readonly = any(a in ("--get", "--get-all", "--list", "-l", "--get-regexp") for a in rest)
    if sub == "stash":
        readonly = bool(rest) and rest[0] in ("list", "show")
    if sub == "tag":
        readonly = (not rest) or rest[0] in ("-l", "--list", "--contains", "--points-at")
    if sub == "worktree":
        readonly = bool(rest) and rest[0] == "list"
    if not readonly:
        deny(f"git {sub} would change state in {gdir}, which is outside the project (kickoff rule 2). "
             "Only read-only git commands are allowed on outside repositories.")
    if envassign.get("GIT_OPTIONAL_LOCKS") != "0" and env.get("GIT_OPTIONAL_LOCKS") != "0":
        deny(f"Read-only git on the outside repository {gdir} must set GIT_OPTIONAL_LOCKS=0 "
             "(kickoff rule 2), e.g. `GIT_OPTIONAL_LOCKS=0 git -C <repo> status`.")


def check_pkg(toks, prog, cwd, env, seg):
    pos = [a for a in toks[1:] if not a.startswith("-")]
    if prog == "uv":
        pos = pos[1:]  # skip "pip"
    sub = pos[0] if pos else ""
    flags = [a for a in toks[1:] if a.startswith("-")]
    if prog in ("pacman", "yay", "paru"):
        installing = any(re.match(r"^-[A-Za-z]*[SRU]", a) for a in flags)
    elif prog in ("conda", "mamba", "micromamba"):
        installing = sub in ("install", "remove", "uninstall", "create", "update", "upgrade", "develop",
                             "clean", "config", "init", "env", "rename") and not (
                             sub == "env" and len(pos) > 1 and pos[1] in ("list", "export"))
    else:
        installing = sub in ("install", "uninstall", "remove", "add", "update", "upgrade", "link",
                             "download", "wheel", "sync", "i", "un", "rm", "ci")
    if not installing:
        return
    if prog in ("apt", "apt-get", "pacman", "yay", "paru", "brew", "gem", "cargo"):
        deny(f"`{prog}` would install outside the project (kickoff rules 1 and 9).")
    if prog in ("npm", "pnpm", "yarn"):
        if "-g" in toks or "--global" in toks or "global" in toks or not inside(cwd):
            deny(f"`{prog}` global or outside install is forbidden; install inside the project only.")
        return
    if prog in ("conda", "mamba", "micromamba"):
        for k, a in enumerate(toks):
            if a in ("-p", "--prefix") and k + 1 < len(toks) and inside(expand(toks[k + 1], cwd, env)):
                return
            if a.startswith("--prefix=") and inside(expand(a.split("=", 1)[1], cwd, env)):
                return
        deny(f"`{prog}` may only change an environment created with --prefix inside the project "
             "(existing environments are read-only, kickoff rule 9).")
    # pip / uv pip: allowed only through an interpreter or pip that lives in the project,
    # or with --target/--prefix inside the project.
    exe = toks[0]
    if os.sep in exe and inside(expand(exe, cwd, env)):
        return
    for k, a in enumerate(toks):
        if a in ("--target", "-t", "--prefix", "--python", "-p") and k + 1 < len(toks) \
                and inside(expand(toks[k + 1], cwd, env)):
            return
        if re.match(r"--(target|prefix|python)=", a) and inside(expand(a.split("=", 1)[1], cwd, env)):
            return
    venv = env.get("VIRTUAL_ENV")
    if prog == "uv" and venv and inside(expand(venv, cwd, env)):
        return
    deny("Package install must target a virtual environment inside the project, e.g. "
         "`.venv/bin/python -m pip install ...` (existing environments are read-only, kickoff rule 9).")


def check_segment(seg, cwd, env):
    """Check one simple command. Returns the (possibly changed) cwd."""
    for t in redirect_targets(seg):
        if outside_write_target(t, cwd, env):
            deny(f"Output redirection to {t} is outside the project.")
    toks = tokens(remove_redirects(seg))
    envassign = {}
    while toks:
        t = toks[0]
        if t in SHELL_KEYWORDS:
            toks = toks[1:]
            continue
        if re.match(r"^[A-Za-z_]\w*=", t):
            k, v = t.split("=", 1)
            envassign[k] = v
            toks = toks[1:]
            continue
        if os.path.basename(t) in PREFIX_CMDS:
            pname = os.path.basename(t)
            if pname == "env" and any(a in ("-C", "--chdir", "-S", "--split-string")
                                      or a.startswith(("--chdir=", "--split-string=")) for a in toks[1:]
                                      if a.startswith("-")):
                deny("env -C/-S cannot be verified by the guard; write the command directly.")
            toks = toks[1:]
            # skip the prefix command's options (with their values) and env assignments
            while toks and (toks[0].startswith("-") or re.match(r"^[A-Za-z_]\w*=", toks[0])):
                if re.match(r"^[A-Za-z_]\w*=", toks[0]):
                    k, v = toks[0].split("=", 1)
                    envassign[k] = v
                    toks = toks[1:]
                    continue
                toks = toks[2:] if toks[0] in PREFIX_OPT_VALUE.get(pname, ()) else toks[1:]
            if pname == "timeout" and toks and re.fullmatch(r"[\d.]+[smhd]?", toks[0]):
                toks = toks[1:]  # the duration
            continue
        break
    if not toks:
        env.update(envassign)  # bare assignment persists in this shell
        return cwd
    lenv = dict(env, **envassign)
    prog = os.path.basename(toks[0])
    args = toks[1:]
    paths = [a for a in args if not a.startswith("-")]

    if prog in ("cd", "pushd"):
        d = expand(paths[0], cwd, lenv) if paths else HOME
        return d if d is not UNRESOLVED else "/__unresolved__"
    if prog == "export":
        for a in args:
            if "=" in a:
                k, v = a.split("=", 1)
                env[k] = v
        return cwd
    if prog in WRITE_DEST:
        tdir = None
        for k, a in enumerate(args):
            if a in ("-t", "--target-directory") and k + 1 < len(args):
                tdir = args[k + 1]
            elif a.startswith("--target-directory="):
                tdir = a.split("=", 1)[1]
        target = tdir or (paths[-1] if paths else None)
        if prog == "scp" and target and ":" in target.split("/")[0]:
            deny("scp to a remote host is not allowed (no outside systems, kickoff rule 6).")
        if prog == "mv":  # mv also removes the sources
            for p in paths:
                if outside_write_target(p, cwd, lenv):
                    deny(f"mv would move/write {p}, which is outside the project.")
        if prog == "rsync" and any(a.startswith("--remove-source") for a in args):
            for p in paths:
                if outside_write_target(p, cwd, lenv):
                    deny(f"rsync --remove-source-files would delete {p} outside the project.")
        if target and outside_write_target(target, cwd, lenv):
            deny(f"{prog} would write to {target}, which is outside the project.")
        return cwd
    if prog in WRITE_ALL:
        for p in paths:
            if outside_write_target(p, cwd, lenv):
                deny(f"{prog} would modify {p}, which is outside the project.")
        if prog in ("mkdir", "touch", "rm", "rmdir") and not paths:
            return cwd
        return cwd
    if prog == "dd":
        for a in args:
            if a.startswith("of=") and outside_write_target(a[3:], cwd, lenv):
                deny(f"dd would write {a[3:]}, which is outside the project.")
        return cwd
    if prog in ("sed", "perl") and any(re.match(r"^-[a-zA-Z]*i", a) or a.startswith("--in-place") for a in args):
        for p in paths[1:] if prog == "sed" else paths:
            if outside_write_target(p, cwd, lenv):
                deny(f"{prog} -i would edit {p}, which is outside the project.")
    if prog == "find" and any(a in ("-delete", "-exec", "-execdir", "-ok", "-fprint", "-fprintf", "-fls") for a in args):
        starts = []
        for a in args:
            if a.startswith("-") or a in ("(", ")", "!"):
                break
            starts.append(a)
        for s in starts or ["."]:
            if outside_write_target(s, cwd, lenv):
                deny(f"find with -delete/-exec on {s}, which is outside the project.")
        if "-exec" in args or "-execdir" in args:
            k = args.index("-exec") if "-exec" in args else args.index("-execdir")
            inner = [a for a in args[k + 1:] if a not in (";", "\\;", "+")]
            if inner:
                check_segment(shlex.join(inner), cwd, lenv)
        return cwd
    if prog == "xargs":
        inner = [a for a in args if not a.startswith("-")]
        if inner and os.path.basename(inner[0]) in (WRITE_DEST | WRITE_ALL | {"dd", "sed", "perl"}):
            if not inside(cwd) or any(os.path.isabs(os.path.expanduser(a)) or a.startswith("~") for a in inner[1:]):
                deny("xargs feeding a file-writing command outside the project (or from an outside directory) "
                     "cannot be verified; use explicit paths inside the project.")
            # Inputs come from stdin and cannot be seen here; require running from inside.
        return cwd
    if prog == "git":
        check_git(toks, cwd, lenv, envassign)
        return cwd
    if GLOBAL_PKG.match(prog) or (prog == "uv" and args[:1] == ["pip"]):
        check_pkg(toks, prog, cwd, lenv, seg)
        return cwd
    if (prog.startswith("python") or prog in ("pip", "pip3")) and "-m" in args:
        k = args.index("-m")
        if k + 1 < len(args) and args[k + 1] in ("pip", "venv", "ensurepip", "conda"):
            if args[k + 1] == "venv":
                for p in [a for a in args[k + 2:] if not a.startswith("-")]:
                    if outside_write_target(p, cwd, lenv):
                        deny(f"python -m venv would create {p} outside the project.")
                return cwd
            if args[k + 1] == "pip":
                sub = [a for a in args[k + 2:]]
                if sub and sub[0] in ("install", "uninstall", "download", "wheel"):
                    exe = toks[0]
                    if not (os.sep in exe and inside(expand(exe, cwd, lenv))):
                        check_pkg(["pip"] + sub, "pip", cwd, lenv, seg)
                return cwd
    if prog in INTERP or re.fullmatch(r"python3(\.\d+)?", prog):
        for k, a in enumerate(args):
            if a in ("-c", "-e", "-E") and k + 1 < len(args):
                check_inline_code(args[k + 1], cwd, lenv, f"Inline {prog} code")
        return cwd
    if prog in SHELLS:
        for k, a in enumerate(args):
            if a == "-c" and k + 1 < len(args):
                check_bash(args[k + 1], cwd, lenv)
        return cwd
    if prog == "eval":
        check_bash(" ".join(args), cwd, lenv)
        return cwd
    if prog in ("curl", "wget"):
        for k, a in enumerate(args):
            if a in ("-o", "--output", "-O", "--output-document", "-P", "--directory-prefix") \
                    and k + 1 < len(args) and not (prog == "curl" and a == "-O"):
                if outside_write_target(args[k + 1], cwd, lenv):
                    deny(f"{prog} would save to {args[k+1]}, outside the project.")
            if a.startswith(("--output=", "--output-document=", "--directory-prefix=")):
                if outside_write_target(a.split("=", 1)[1], cwd, lenv):
                    deny(f"{prog} would save outside the project.")
        if (prog == "wget" or "-O" in args or "--remote-name" in args) and not inside(cwd):
            deny(f"{prog} would save into the current directory {cwd}, outside the project.")
        return cwd
    if prog in ("tar", "unzip", "7z", "gunzip", "gzip", "bunzip2", "xz", "zstd"):
        dest = None
        for k, a in enumerate(args):
            if a in ("-C", "--directory", "-d") and k + 1 < len(args):
                dest = args[k + 1]
            elif a.startswith("--directory="):
                dest = a.split("=", 1)[1]
            elif a.startswith("-o") and prog == "7z":
                dest = a[2:]
        extracting = prog != "tar" or any(re.match(r"^-?[a-zA-Z]*[xc]", a) for a in args[:1]) \
            or "--extract" in args or "--create" in args
        if extracting:
            if dest is not None:
                if outside_write_target(dest, cwd, lenv):
                    deny(f"{prog} would write into {dest}, outside the project.")
            elif not inside(cwd):
                deny(f"{prog} would write into the current directory {cwd}, outside the project.")
            if prog == "tar":
                for k, a in enumerate(args):
                    if (a in ("-f", "--file") or re.match(r"^-?[a-zA-Z]*c[a-zA-Z]*f$", a)) and k + 1 < len(args) \
                            and re.match(r"^-?[a-zA-Z]*c", args[0]) and outside_write_target(args[k + 1], cwd, lenv):
                        deny(f"tar would create the archive {args[k+1]} outside the project.")
        return cwd
    if prog == "taskset":
        check_taskset(args, cwd, lenv)
        return cwd
    if prog == "numactl":
        for k, a in enumerate(args):
            spec = None
            if a in ("-C", "--physcpubind") and k + 1 < len(args):
                spec = args[k + 1]
            elif a.startswith("--physcpubind="):
                spec = a.split("=", 1)[1]
            if spec is not None:
                check_cores(parse_cpu_list(spec), "numactl")
        return cwd
    if prog == "systemctl" and any(a in ("set-property", "edit", "enable", "disable", "mask",
                                         "stop", "kill", "restart", "daemon-reload") for a in args):
        deny("systemctl changes affect units outside this project; ask the owner.")
    if prog == "systemd-run":
        k = 0
        with_val = {"-p", "--property", "--unit", "-u", "--slice", "-E", "--setenv",
                    "--description", "--working-directory", "-M", "--machine", "--uid", "--gid", "--nice"}
        while k < len(args) and args[k].startswith("-"):
            if "AllowedCPUs" in args[k] or (args[k] in ("-p", "--property") and k + 1 < len(args)
                                           and "AllowedCPUs" in args[k + 1]):
                pass  # has no effect on this machine; harmless
            k += 2 if args[k] in with_val else 1
        if k < len(args):
            check_segment(shlex.join(args[k:]), cwd, lenv)
        return cwd
    if prog in ("ssh", "sbatch", "srun", "salloc", "scancel"):
        deny(f"`{prog}` reaches an outside system (kickoff rule 6); ask the owner.")
    return cwd


def check_bash(cmd, cwd, env):
    main_cmd, bodies = strip_heredocs(cmd)
    for line, body in bodies:
        if re.search(r"\b(bash|sh|zsh|dash)\b(?!\S*\.)", line) and not re.search(r"\b(python\S*|perl|ruby|node)\b", line):
            check_bash(body, cwd, env)
        elif re.search(r"\b(python\S*|perl|ruby|node|Rscript|julia)\b", line):
            check_inline_code(body, cwd, env, "Heredoc code")
    for seg in split_segments(main_cmd):
        cwd = check_segment(seg, cwd, env)
    return cwd


def main():
    raw = sys.stdin.read()
    data = json.loads(raw)
    tool = data.get("tool_name", "")
    ti = data.get("tool_input") or {}
    cwd = os.path.realpath(data.get("cwd") or os.getcwd())
    try:
        if tool == "Bash":
            env = dict(os.environ)
            env.setdefault("HOME", HOME)
            env["PWD"] = cwd
            env["CLAUDE_PROJECT_DIR"] = PROJECT
            check_bash(ti.get("command", ""), cwd, env)
        elif tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
            check_file_tool(ti, cwd)
    except SystemExit:
        raise
    except Exception as e:  # fail closed
        deny(f"guard error ({type(e).__name__}: {e}); call denied to be safe. "
             "Rephrase the command more simply or report this to the owner.")
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        deny(f"guard could not read its input ({type(e).__name__}: {e}).")

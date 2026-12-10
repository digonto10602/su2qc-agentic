"""Tests for .claude/hooks/confine.py (kickoff rule 1: write only inside the project).

Each case feeds the hook the same JSON Claude Code sends before a tool call and checks
whether the call is denied. Standard library only; run with
    /usr/bin/python3 -I -B -m unittest discover -s tests/guard -v
Nothing here writes outside the project: the hook only inspects the commands.
"""
import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOK = os.path.join(ROOT, ".claude", "hooks", "confine.py")
SKQD = os.path.expanduser("~/Projects/su2qc-skqd")
ENC = os.path.expanduser("~/Projects/su2qc-encoding")
HOME = os.path.expanduser("~")


def run_hook(tool, tool_input, cwd=ROOT):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=ROOT)
    env.pop("GIT_OPTIONAL_LOCKS", None)
    p = subprocess.run([sys.executable, "-I", "-B", HOOK],
                       input=json.dumps({"tool_name": tool, "tool_input": tool_input, "cwd": cwd}),
                       capture_output=True, text=True, env=env, timeout=20)
    if p.returncode != 0:
        raise AssertionError(f"hook exited {p.returncode}: {p.stderr}")
    if not p.stdout.strip():
        return None
    out = json.loads(p.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    return out["permissionDecisionReason"]


def bash(cmd, cwd=ROOT):
    return run_hook("Bash", {"command": cmd}, cwd)


class FileTools(unittest.TestCase):
    def test_write_inside_allowed(self):
        self.assertIsNone(run_hook("Write", {"file_path": f"{ROOT}/engine/x.py", "content": ""}))
        self.assertIsNone(run_hook("Edit", {"file_path": "docs/design.md"}))

    def test_write_outside_denied(self):
        for path in [f"{SKQD}/src/skqd/exact.py", f"{ENC}/README.md",
                     os.path.expanduser("~/.claude/settings.json"), "/tmp/x", "../other/x",
                     f"{ROOT}/../su2qc-skqd/x", f"{ROOT}-evil/x"]:
            with self.subTest(path=path):
                self.assertIsNotNone(run_hook("Write", {"file_path": path, "content": ""}))
        self.assertIsNotNone(run_hook("NotebookEdit", {"notebook_path": f"{SKQD}/a.ipynb"}))
        self.assertIsNotNone(run_hook("MultiEdit", {"file_path": f"{ENC}/a.py"}))

    def test_symlink_pointing_outside_denied(self):
        link = os.path.join(ROOT, "tests", "guard", "_link_out")
        try:
            os.symlink("/tmp", link)
            self.assertIsNotNone(run_hook("Write", {"file_path": f"{link}/x"}))
        finally:
            os.unlink(link)


class BashAllowed(unittest.TestCase):
    def test_allowed(self):
        cmds = [
            "ls -la; pwd",
            f"cat {SKQD}/README.md | head",
            "echo hi > notes/x.md 2>&1",
            "echo hi >> results/out.txt 2>/dev/null",
            f"cp {SKQD}/src/a.py work/a.py",
            "mkdir -p work reports/tests && touch work/.keep",
            f"git clone --no-hardlinks {SKQD} work/su2qc-skqd",
            "git status && git add -A && git commit -m x",
            f"GIT_OPTIONAL_LOCKS=0 git -C {SKQD} status --porcelain",
            f"export GIT_OPTIONAL_LOCKS=0; git -C {ENC} log --oneline -5",
            f"cd {SKQD} && GIT_OPTIONAL_LOCKS=0 git rev-parse HEAD",
            "python3 -c \"print(1 if 2 > 1 else 0)\"",
            "grep -rn 'a > b' docs/",
            "Z=work/tmp; mkdir -p $Z && cp docs/design.md $Z/",
            "for f in docs/*.md; do wc -l docs/design.md; done",
            ".venv/bin/python -m pip install numpy",
            "python3 -m venv .venv",
            "conda run -n coding python work/x.py --update",
            "conda env list",
            "pip list",
            "find work -name '*.pyc' -delete",
            "tar -xzf work/a.tgz -C work/",
            "curl -s https://example.org -o work/page.html",
            f"cat > notes/plan.md <<'EOF'\nsee {SKQD}/src > the old code\nEOF",
            "sed -i 's/a/b/' docs/design.md",
            "nvidia-smi; free -g; nproc",
            "echo $(date) > notes/stamp.txt",
        ]
        for c in cmds:
            with self.subTest(cmd=c):
                self.assertIsNone(bash(c), msg=c)


class BashDenied(unittest.TestCase):
    def test_denied(self):
        cmds = [
            f"echo x > {SKQD}/x",
            f"echo x >> ~/.bashrc",
            "echo x > /tmp/y",
            f"echo x &> {ENC}/log",
            f"echo x | tee {SKQD}/log",
            f"cp docs/design.md {SKQD}/",
            f"cp -t {ENC} docs/design.md",
            f"mv {SKQD}/a work/",
            f"rm -f {SKQD}/x",
            f"rm -rf ~/.claude/projects/foo",
            f"mkdir {ENC}/new",
            f"touch ~/x",
            f"sed -i 's/a/b/' {SKQD}/README.md",
            f"dd if=/dev/zero of={SKQD}/z bs=1 count=1",
            f"ln -s {ROOT}/a {SKQD}/a",
            f"cd {SKQD} && touch x",
            f"cd {SKQD}; echo x > y",
            f"cd ~/Projects && rm -r su2qc-skqd/tmp",
            f"git -C {SKQD} commit -m x",
            f"cd {SKQD} && git checkout main",
            f"git -C {ENC} stash",
            f"git -C {SKQD} status",                          # missing GIT_OPTIONAL_LOCKS=0
            f"git -C {SKQD} pull",
            f"git clone {SKQD} /tmp/clone",
            f"git clone {SKQD}",                              # implicit destination
            "git push origin main" if False else f"git --git-dir={SKQD}/.git reset HEAD~1",
            f"python3 -c \"open('{SKQD}/x','w').write('1')\"",
            f"python3 -c \"import os; os.remove('{HOME}/.bashrc')\"",
            f"python3 - <<'EOF'\nimport shutil\nshutil.rmtree('{SKQD}/src')\nEOF",
            f"bash -c 'echo x > {ENC}/f'",
            f"sh -c \"rm {SKQD}/a\"",
            f"eval 'rm {SKQD}/a'",
            f"bash <<'EOF'\nrm -rf {SKQD}/src\nEOF",
            f"find {SKQD} -name '*.pyc' -delete",
            f"find {ENC} -type f -exec rm {{}} \\;",
            "pip install numpy",
            "python3 -m pip install --user numpy",
            "conda install -n coding numpy",
            "mamba create -n newenv python",
            "sudo pacman -S foo",
            "npm install -g something",
            f"tar -xzf work/a.tgz -C {SKQD}",
            "curl -s https://example.org -o /tmp/page.html",
            f"cd {SKQD} && wget https://example.org/x",
            f"for f in {SKQD}/*.py; do rm \"$f\"; done",
            "echo x > $UNKNOWN_VAR/file",
            f"cd $(echo {SKQD}) && touch x",
            f"echo $(rm {SKQD}/a)",
            f"timeout 10 rm {SKQD}/a",
            f"env FOO=1 cp docs/design.md {ENC}/",
            "ssh perlmutter ls",
            "sbatch job.sh",
            f"rsync -a work/ {SKQD}/",
            f"truncate -s 0 {SKQD}/log",
            f"chmod -x {SKQD}/run.sh",
            f"ls | xargs rm",                                  # allowed only from inside: cwd is inside -> see below
        ]
        cmds.pop()  # the xargs case is tested separately
        for c in cmds:
            with self.subTest(cmd=c):
                self.assertIsNotNone(bash(c), msg=c)

    def test_cwd_outside(self):
        # Claude Code's persistent shell may sit outside the project.
        self.assertIsNotNone(bash("touch x", cwd=SKQD))
        self.assertIsNotNone(bash("ls | xargs rm", cwd=SKQD))
        self.assertIsNotNone(bash("git commit -am x", cwd=SKQD))
        self.assertIsNone(bash("GIT_OPTIONAL_LOCKS=0 git log -1", cwd=SKQD))
        self.assertIsNone(bash("ls -la", cwd=SKQD))

    def test_core_share(self):
        # Share agreed with the other sessions: config/resources.json "cores"; 18-19 never.
        with open(os.path.join(ROOT, "config", "resources.json")) as f:
            share = json.load(f)["cores"]
        self.assertIsNone(bash(f"taskset -c {share} python3 work/x.py"))
        self.assertIsNone(bash(f"nice -n 10 taskset -c {share} /usr/bin/python3 -I -B tests/guard/test_confine.py"))
        self.assertIsNone(bash("taskset -cp 12345"))                     # query only
        for c in ["taskset -c 4-7 python3 x.py", "taskset -c 0-19 make", "taskset -c 18 python3 x.py",
                  "taskset -c 7-9,19 python3 x.py", "taskset 0xC0000 python3 x.py",   # mask = cores 18,19
                  "taskset 0x1 python3 x.py", "taskset -a -cp 0-6 12345", "taskset -pc 18-19 12345",
                  "numactl --physcpubind=10-12 python3 x.py", "numactl -C 18 python3 x.py",
                  "systemctl --user set-property su2qc.slice MemoryMax=3G",
                  f"taskset -c {share} rm {SKQD}/x",                       # inner command still checked
                  f"systemd-run --user --scope -p MemoryMax=3G rm {SKQD}/x",
                  f"stdbuf -o L rm {SKQD}/x", f"nice -n 10 rm {SKQD}/x", f"ionice -c 3 rm {SKQD}/x",
                  f"timeout -s KILL 10 rm {SKQD}/x", f"timeout 10s nice -n 5 rm {SKQD}/x",
                  f"env -C {SKQD} touch x"]:
            with self.subTest(cmd=c):
                self.assertIsNotNone(bash(c), msg=c)
        self.assertIsNone(bash(f"systemd-run --user --scope -p MemoryMax=3G -p MemorySwapMax=0 "
                               f"taskset -c {share} python3 work/x.py"))

    def test_fail_closed_on_bad_input(self):
        p = subprocess.run([sys.executable, "-I", "-B", HOOK], input="not json",
                           capture_output=True, text=True, timeout=20)
        self.assertIn('"deny"', p.stdout)


if __name__ == "__main__":
    unittest.main()

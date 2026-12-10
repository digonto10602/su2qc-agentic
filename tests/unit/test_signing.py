"""Unit tests of engine/signing.py (step 1.6): fail-closed verification of OpenSSH file signatures.

Keys are throw-away, made with ``ssh-keygen -f <file in the test's temporary folder>``, never anything under ~/.ssh.
"""
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from _util import ROOT, tmpdir
from engine import signing as S


def keygen(directory, name):
    key = directory / name
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "unit", "-f", str(key)], check=True,
                   capture_output=True, stdin=subprocess.DEVNULL, timeout=30)
    return key


def sign(key, path, namespace="su2qc-agentic"):
    subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(key), "-n", namespace, str(path)], check=True,
                   capture_output=True, stdin=subprocess.DEVNULL, timeout=30)
    return str(path) + ".sig"


def signers_file(path, *pairs):
    """pairs of (identity, public key file)"""
    lines = []
    for identity, pub in pairs:
        kind, blob = Path(str(pub) + ".pub").read_text().split()[:2]
        lines.append(f"{identity} {kind} {blob}\n")
    path.write_text("".join(lines))
    return str(path)


class SigningCase(unittest.TestCase):
    def setUp(self):
        self.dir = tmpdir(self)
        self.owner = keygen(self.dir, "owner")
        self.other = keygen(self.dir, "other")
        self.file = self.dir / "a.json"
        self.file.write_text('{"kind": "paid-task"}')
        self.signers = signers_file(self.dir / "allowed_signers", ("owner", self.owner))

    def test_valid_and_changed(self):
        sig = sign(self.owner, self.file)
        self.assertTrue(S.verify(str(self.file), sig, self.signers))
        self.file.write_text('{"kind": "long-run"}')
        self.assertFalse(S.verify(str(self.file), sig, self.signers))

    def test_pathlike_arguments(self):
        sig = sign(self.owner, self.file)
        self.assertTrue(S.verify(self.file, sig, self.signers))

    def test_stranger_namespace_and_identity(self):
        self.assertFalse(S.verify(str(self.file), sign(self.other, self.file), self.signers))
        sig = sign(self.owner, self.file, namespace="file")
        self.assertFalse(S.verify(str(self.file), sig, self.signers))
        sig = sign(self.owner, self.file)
        self.assertFalse(S.verify(str(self.file), sig, self.signers, identity="somebody"))
        self.assertFalse(S.verify(str(self.file), sig, self.signers, namespace="file"))
        # a key listed under another name does not count as the owner
        names = signers_file(self.dir / "named", ("friend", self.owner))
        self.assertFalse(S.verify(str(self.file), sig, names))

    def test_missing_or_empty_inputs(self):
        sig = sign(self.owner, self.file)
        self.assertFalse(S.verify(str(self.dir / "nofile"), sig, self.signers))
        self.assertFalse(S.verify(str(self.file), str(self.dir / "nosig"), self.signers))
        self.assertFalse(S.verify(str(self.file), sig, str(self.dir / "nosigners")))
        (self.dir / "empty").write_text("")
        self.assertFalse(S.verify(str(self.file), sig, str(self.dir / "empty")))
        (self.dir / "junk.sig").write_text("not a signature\n")
        self.assertFalse(S.verify(str(self.file), str(self.dir / "junk.sig"), self.signers))
        self.assertFalse(S.verify(str(self.dir), sig, self.signers))                 # a folder is not a file

    def test_tool_failures_fail_closed(self):
        sig = sign(self.owner, self.file)
        for tool in ("/nonexistent/ssh-keygen", "", "/bin/true-not-there"):
            self.assertFalse(S.verify(str(self.file), sig, self.signers, ssh_keygen=tool), tool)
        # a tool that answers "success" without saying "Good" must not pass
        self.assertFalse(S.verify(str(self.file), sig, self.signers, ssh_keygen="/usr/bin/true"))
        self.assertFalse(S.verify(str(self.file), sig, self.signers, ssh_keygen="/usr/bin/false"))

    def test_timeout_and_bad_types_fail_closed(self):
        sig = sign(self.owner, self.file)
        with mock.patch.object(S.subprocess, "run", side_effect=subprocess.TimeoutExpired("x", 1)):
            self.assertFalse(S.verify(str(self.file), sig, self.signers))
        self.assertFalse(S.verify(None, sig, self.signers))
        self.assertFalse(S.verify(str(self.file), sig, self.signers, identity=""))
        self.assertFalse(S.verify(str(self.file) + "\0", sig, self.signers))

    def test_tool_always_gets_a_file_argument(self):
        sig = sign(self.owner, self.file)
        with mock.patch.object(S.subprocess, "run", wraps=subprocess.run) as run:
            S.verify(str(self.file), sig, self.signers)
        argv = run.call_args[0][0]
        self.assertEqual(argv[argv.index("-f") + 1], self.signers)
        self.assertTrue(str(self.signers).startswith(str(ROOT)))


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Tests for the reusable workflows' supply-chain pins (Amperstrand/.github#4).

Stdlib only. Nothing here reaches the network, Docker or GitHub: the gitleaks
install step is read from the workflow's YAML TEXT (single source — the script
is not duplicated here) and executed against a temp-dir fixture in which
`curl` is a shim that copies fixture files and `docker` is a shim that
records its arguments and returns a chosen exit code.

Run:  python3 -m unittest -v tests/test_workflows.py
   or python3 tests/test_workflows.py
"""
import hashlib
import io
import os
import pathlib
import py_compile
import re
import shutil
import subprocess
import tarfile
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
GITLEAKS = ROOT / ".github" / "workflows" / "gitleaks.yml"
SHA = r"[0-9a-f]{40}"
ACTIVE_USES = re.compile(r"^\s*-?\s*uses:\s*(\S+)")
PINNED_USES = re.compile(rf"^\s*-?\s*uses:\s*(\S+@{SHA})\s+#\s*v\d[\w.]*\b")
# 16 third-party uses: on 2026-12-30 (7 checkout, 3 rust-toolchain, 3 rust-cache,
# 1 cargo-machete, 1 cargo-deny-action, 1 changelog-enforcer). Grows only when a
# step is added; a drop means a pin was lost.
KNOWN_THIRD_PARTY_USES = 16

# --- static checks ---------------------------------------------------------------

def uses_problems(text, fname):
    """One message per active `uses:` line that is not `owner/repo@<40-hex> # vX.Y.Z`."""
    out, n = [], 0
    for no, line in enumerate(text.splitlines(), 1):
        m = ACTIVE_USES.match(line)
        if not m:
            continue
        n += 1
        if not PINNED_USES.match(line):
            out.append(f"{fname}:{no}: `{m.group(1)}` is not a full-SHA pin with a `# vX.Y.Z` comment")
    return out, n


IMAGE_TAG = re.compile(r"(?<![\w./-])[\w.-]+/[\w./-]+:[\w.-]+")   # user/repo:tag (not a -v /path:/path mapping)
IMAGE_VAR = re.compile(r"\$\{?(\w+)\}?")


def docker_tag_problems(text, fname, env=None):
    """`docker pull|run` by a bare tag (image:name) instead of image@sha256:…
    A variable token is resolved through `env` (the step's env block)."""
    out = []
    for no, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        m = re.search(r"docker\s+(pull|run)\b(.*)", line)
        if not m:
            continue
        args = m.group(2)
        for ref in IMAGE_TAG.findall(args):
            out.append(f"{fname}:{no}: docker {m.group(1)} … `{ref}` is a tag, not a digest")
        values = [args] + [(env or {}).get(v, "") for v in IMAGE_VAR.findall(args)]
        if not any("@sha256:" in v for v in values):
            out.append(f"{fname}:{no}: docker {m.group(1)} names no digest-pinned image")
    return out


def gitleaks_install_step(text):
    """(env, run) of the `Install gitleaks` step, read from the YAML text (no YAML library)."""
    lines = text.splitlines()
    start = next(i for i, l in enumerate(lines) if re.match(r"^\s*- name: Install gitleaks\b", l))
    base = len(lines[start]) - len(lines[start].lstrip())
    env, run, mode = {}, [], None
    for l in lines[start + 1:]:
        if not l.strip():
            if mode == "run":
                run.append("")
            continue
        ind = len(l) - len(l.lstrip())
        if ind <= base:
            break
        if ind == base + 2:
            mode = {k: k for k in ("env", "run")}.get(re.match(r"(\w+):", l.strip()).group(1))
            continue
        if mode == "env":
            m = re.match(r'(\w+):\s*"(.*)"\s*$', l.strip())
            env[m.group(1)] = m.group(2)
        elif mode == "run":
            run.append(l[base + 4:])
    while run and not run[-1]:
        run.pop()
    return env, "\n".join(run) + "\n"


def code_lines(run):
    return [l for l in run.splitlines() if l.strip() and not l.lstrip().startswith("#")]


# --- fixture runner ---------------------------------------------------------------

CURL_SHIM = """#!/usr/bin/env bash
# test double: serves $FIXTURE_DIR/<url basename>; a missing file is a failed download.
out=""; url=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) out="$2"; shift 2 ;;
    http*) url="$1"; shift ;;
    *) shift ;;
  esac
done
src="$FIXTURE_DIR/$(basename "$url")"
if [ ! -f "$src" ]; then echo "curl shim: no fixture for $url" >&2; exit 22; fi
cp "$src" "$out"
"""
DOCKER_SHIM = """#!/usr/bin/env bash
# test double: records its arguments, returns $DOCKER_RC (default 1 = unavailable).
echo "$*" >> "${DOCKER_LOG:-/dev/null}"
exit "${DOCKER_RC:-1}"
"""
VERSION = "8.30.1"
SUMS = f"gitleaks_{VERSION}_checksums.txt"
TGZ = f"gitleaks_{VERSION}_linux_x64.tar.gz"
OTHER = f"gitleaks_{VERSION}_darwin_arm64.tar.gz"


def fake_tarball(marker="8.30.1"):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, body, mode in (("gitleaks", f'#!/bin/sh\necho "{marker}"\n', 0o755),
                                 ("README.md", "fixture\n", 0o644)):
            ti = tarfile.TarInfo(name)
            ti.size, ti.mode = len(body), mode
            t.addfile(ti, io.BytesIO(body.encode()))
    return buf.getvalue()


def checksums_file(entries):
    return "".join(f"{h}  {n}\n" for n, h in entries.items()).encode()


TARBALL = fake_tarball()
TAR_HASH = hashlib.sha256(TARBALL).hexdigest()
OTHER_HASH = "0" * 64


def good_fixture():
    return {SUMS: checksums_file({OTHER: OTHER_HASH, TGZ: TAR_HASH}), TGZ: TARBALL}


def run_install_step(fixture, docker_rc=1, env_overrides=None):
    """Run the workflow's real install-step text against `fixture`. Returns a dict."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        bindir, fix, shim = (tmp / d for d in ("bindir", "fixture", "shim"))
        for d in (bindir, fix, shim):
            d.mkdir()
        for name, data in fixture.items():
            (fix / name).write_bytes(data)
        for name, body in (("curl", CURL_SHIM), ("docker", DOCKER_SHIM)):
            (shim / name).write_text(body)
            (shim / name).chmod(0o755)
        step_env, run = gitleaks_install_step(GITLEAKS.read_text())
        (tmp / "step.sh").write_text(run)
        github_env, docker_log = tmp / "github_env", tmp / "docker.log"
        # GitHub runs `run:` with `bash -e {0}`; the script adds `set -uo pipefail` itself.
        proc = subprocess.run(
            ["bash", "-eo", "pipefail", str(tmp / "step.sh")], cwd=tmp,
            capture_output=True, text=True,
            env={**os.environ, "PATH": f"{shim}:{os.environ.get('PATH', '')}", "RUNNER_TEMP": str(bindir),
                 "GITHUB_ENV": str(github_env), "FIXTURE_DIR": str(fix), "DOCKER_RC": str(docker_rc),
                 "DOCKER_LOG": str(docker_log), **step_env, **(env_overrides or {})})
        # sampled INSIDE the temp dir's lifetime: the negatives below must not pass
        # because the directory is already gone.
        return {"rc": proc.returncode, "out": proc.stdout + proc.stderr,
                "extracted": (bindir / "gitleaks").exists(),
                "executable": os.access(bindir / "gitleaks", os.X_OK),
                "bindir": str(bindir), "cwd": str(tmp),
                "github_env": github_env.read_text() if github_env.exists() else "",
                "docker_args": docker_log.read_text() if docker_log.exists() else ""}


def gitleaks_cmd(result):
    """GITLEAKS_CMD as the job would see it: the one-line form or the <<EOF form."""
    text = result["github_env"]
    m = (re.search(r"^GITLEAKS_CMD=(.*)$", text, re.M)
         or re.search(r"^GITLEAKS_CMD<<GITLEAKS_EOF\n(.*)\nGITLEAKS_EOF$", text, re.M))
    return m.group(1) if m else ""


# --- tests ----------------------------------------------------------------------

class ActionPins(unittest.TestCase):
    def test_workflows_found(self):
        self.assertEqual([f.name for f in WORKFLOWS], ["gitleaks.yml", "pr-conflict-sentinel.yml", "rust-embedded.yml"])

    def test_every_active_uses_is_a_full_sha_pin_with_version_comment(self):
        problems, total = [], 0
        for f in WORKFLOWS:
            p, n = uses_problems(f.read_text(), f.name)
            problems += p
            total += n
        self.assertEqual(problems, [])
        self.assertEqual(total, KNOWN_THIRD_PARTY_USES)

    def test_negative_mutable_or_uncommented_refs_are_reported(self):
        bad = ("      - uses: actions/checkout@v4\n"
               "        uses: dtolnay/rust-toolchain@stable\n"
               "      - uses: a/b@0123456789abcdef0123456789abcdef01234567\n"
               "      - uses: a/b@0123456789abcdef0123456789abcdef01234567 # stable\n"
               "      # uses: commented/out@main\n")
        problems, n = uses_problems(bad, "neg.yml")
        self.assertEqual(n, 4)                       # the commented line is not an active uses
        self.assertEqual(len(problems), 4, problems)  # tag, branch, no comment, non-version comment

    def test_caller_template_never_advertises_a_branch(self):
        for f in WORKFLOWS:
            self.assertNotRegex(f.read_text(), r"Amperstrand/\.github/\.github/workflows/[\w.-]+\.yml@(main|master)\b",
                                f"{f.name} still tells callers to use @main")
            self.assertRegex(f.read_text(), r"Amperstrand/\.github/\.github/workflows/[\w.-]+\.yml@<full-sha>",
                             f"{f.name} does not show the SHA form of the caller template")


class GitleaksInstall(unittest.TestCase):
    def setUp(self):
        self.env, self.run = gitleaks_install_step(GITLEAKS.read_text())

    def test_pins_have_the_right_shape(self):
        self.assertEqual(self.env["VERSION"], VERSION)
        self.assertRegex(self.env["TGZ_SHA256"], r"^[0-9a-f]{64}$")
        self.assertRegex(self.env["IMAGE"], r"^zricethezav/gitleaks@sha256:[0-9a-f]{64}$")

    def test_no_docker_pull_or_run_by_tag(self):
        problems = []
        for f in WORKFLOWS:
            problems += docker_tag_problems(f.read_text(), f.name, env=self.env if f == GITLEAKS else None)
        self.assertEqual(problems, [])
        # negative: a bare tag, and a run line whose image has no digest at all
        self.assertEqual(docker_tag_problems('      run: docker pull -q "zricethezav/gitleaks:v8.30.1"\n', "neg.yml"),
                         ["neg.yml:1: docker pull … `zricethezav/gitleaks:v8.30.1` is a tag, not a digest",
                          "neg.yml:1: docker pull names no digest-pinned image"])
        self.assertEqual(len(docker_tag_problems('      run: docker run --rm -v "$PWD:/src" zricethezav/gitleaks\n', "neg.yml")), 1)
        self.assertEqual(docker_tag_problems('      run: docker pull -q "$IMAGE"\n', "neg.yml", env={"IMAGE": "a/b@sha256:" + "0" * 64}), [])

    def test_checksum_is_verified_before_extraction(self):
        code = code_lines(self.run)
        at = lambda needle: next(i for i, l in enumerate(code) if needle in l)
        fetch_sums, fetch_tgz, verify, extract = (at('_checksums.txt" "$SUMS"'), at('_linux_x64.tar.gz" "$TGZ"'),
                                                  at("sha256sum -c"), at("tar -xzf"))
        self.assertLess(fetch_sums, fetch_tgz)
        self.assertLess(fetch_tgz, verify)
        self.assertLess(verify, extract)
        # two checks: the pin in this workflow and the release's checksums file
        self.assertEqual(sum("sha256sum -c" in l for l in code), 2)
        self.assertTrue(any('echo "$TGZ_SHA256' in l and "sha256sum -c" in l for l in code))
        self.assertTrue(any('grep " gitleaks_' in l and "sha256sum -c" in l for l in code))
        # ... and the extraction sits in the same && chain, behind the checks
        chain = "\n".join(code[fetch_sums:extract + 1])
        self.assertNotRegex(chain, r"\n\s*(if|elif|else|fi)\b")

    def test_fixture_ok_installs_verified_binary(self):
        r = run_install_step(good_fixture(), env_overrides={"TGZ_SHA256": TAR_HASH})
        self.assertEqual(r["rc"], 0, r["out"])
        self.assertTrue(r["extracted"] and r["executable"], r["out"])
        self.assertEqual(gitleaks_cmd(r), f"{r['bindir']}/gitleaks")
        self.assertEqual(r["out"].count(": OK"), 2, r["out"])
        self.assertEqual(r["docker_args"], "")

    def test_fixture_tampered_tarball_is_refused_and_nothing_extracted(self):
        """Negative tamper case: the served tarball is not the one the checksums file vouches for."""
        fx = good_fixture()
        fx[TGZ] = fake_tarball("tampered")
        self.assertNotEqual(hashlib.sha256(fx[TGZ]).hexdigest(), TAR_HASH)
        r = run_install_step(fx, env_overrides={"TGZ_SHA256": TAR_HASH})
        self.assertNotEqual(r["rc"], 0)
        self.assertFalse(r["extracted"], "a tarball that failed verification was extracted")
        self.assertEqual(gitleaks_cmd(r), "")
        self.assertIn("FAILED", r["out"])

    def test_fixture_checksums_file_alone_cannot_vouch_for_a_swapped_release(self):
        """Sum file and tarball agree, but not with the pin reviewed in this repo -> refused."""
        swapped = fake_tarball("swapped")
        fx = {SUMS: checksums_file({TGZ: hashlib.sha256(swapped).hexdigest()}), TGZ: swapped}
        r = run_install_step(fx)
        self.assertNotEqual(r["rc"], 0)
        self.assertFalse(r["extracted"])
        self.assertEqual(gitleaks_cmd(r), "")

    def test_fixture_missing_checksums_entry_refuses(self):
        fx = good_fixture()
        fx[SUMS] = checksums_file({OTHER: OTHER_HASH})
        r = run_install_step(fx, env_overrides={"TGZ_SHA256": TAR_HASH})
        self.assertNotEqual(r["rc"], 0)
        self.assertFalse(r["extracted"])

    def test_fixture_fallback_pulls_and_runs_by_digest(self):
        fx = good_fixture()
        del fx[TGZ]                                   # the binary download fails
        r = run_install_step(fx, docker_rc=0)
        self.assertEqual(r["rc"], 0, r["out"])
        self.assertIn(f"pull -q {self.env['IMAGE']}", r["docker_args"])
        self.assertFalse(r["extracted"])
        self.assertEqual(gitleaks_cmd(r), f"docker run --rm -v {r['cwd']}:/src -w /src {self.env['IMAGE']}")
        self.assertNotIn(":v" + VERSION, gitleaks_cmd(r))

    def test_fixture_no_fallback_refuses_with_install_not_leak_error(self):
        r = run_install_step({SUMS: checksums_file({TGZ: TAR_HASH})})   # tarball download fails, no docker
        self.assertNotEqual(r["rc"], 0)
        self.assertFalse(r["extracted"])
        self.assertIn("INSTALL failed", r["out"])
        self.assertIn("NOT a leak finding", r["out"])


class Tooling(unittest.TestCase):
    def test_tests_compile(self):
        py_compile.compile(pathlib.Path(__file__), doraise=True)

    def test_actionlint(self):
        if not shutil.which("actionlint"):
            self.skipTest("actionlint is not installed locally — NOT RUN (no system-wide installs from a test)")
        for f in WORKFLOWS:
            subprocess.run(["actionlint", str(f)], check=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)

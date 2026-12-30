# Amperstrand/.github

Org-level REUSABLE WORKFLOWS only. GitHub requires org workflows to live
here (consumed via `uses: Amperstrand/.github/...`).

All other ops content — tooling, practice docs, lessons, session
blueprints — lives in [Amperstrand/amperstrand-ops](../amperstrand-ops)
(the single ops home).

## Workflows

- `rust-embedded.yml` — shared embedded Rust CI (from amp-embedded-common): fmt,
  clippy, host tests — and, opt-in since 2026-12-23, the gates the BSP grew in its
  audit: `msrv`, `unused-deps` (cargo-machete), `cargo-deny` (advisories reported,
  bans/licenses/sources blocking), `changelog-check`. One definition; each repo opts
  in with inputs, after running each gate locally on what it will see.
- `gitleaks.yml` — org-wide secret scanning (pinned binary, full history)
- `pr-conflict-sentinel.yml` — advisory warning when two open PRs close the same issues

## Pinning

### Callers pin this repository

A reusable workflow runs inside every caller's CI with the caller's token, so
callers reference it by a **full commit SHA of this repository**, never by
`@main` — the rule GitHub gives for third-party actions applies unchanged.
The live example is `Amperstrand/bolty-rs`, `.github/workflows/ci.yml`:

```yaml
jobs:
  ci:
    uses: Amperstrand/.github/.github/workflows/rust-embedded.yml@2dddd3cb8dd68a48e2f1bba25ef4e0404bbf1502
```

A pinned caller moves only in a reviewed PR of its own, so a change here
reaches it only when its maintainer chooses; an `@main` caller takes every
change at once. Census on 2026-12-30 (GitHub code search, default branches):
35 active `uses:` across the Amperstrand and OpenTollGate orgs, **32 on
`@main`** and 3 on a SHA (bolty-rs, esp-boards, gm65-scanner — all on
`rust-embedded.yml`). Moving those 32 is enrollment work (#3), not a change
in this repository.

Tags (`uses: …@v1.2.3`) are the alternative: more readable, but mutable
unless protected. None are created here — the owner's call (issue #4).

### Pins inside these workflows

- Every third-party action: `owner/repo@<40-hex commit> # vX.Y.Z` — the
  comment names the released version the tag pointed at when pinned.
- gitleaks: the tarball's SHA-256 is pinned in the install step's `env`
  (`TGZ_SHA256`) and cross-checked against the release's own checksums file
  before anything is extracted; the Docker fallback is pulled and run by
  `@sha256:` digest (`IMAGE`).
- `tests/test_workflows.py` (stdlib Python, no network) fails on a `uses:`
  that regresses to a tag or branch or loses its version comment, on a
  `docker pull` by tag, on an install step that extracts before verifying,
  and runs the real install-step text against a tampered fixture.

### Bumping a pin

1. **Resolve the new commit.** A tag: `gh api repos/OWNER/REPO/git/ref/tags/TAG`
   → `.object.sha`; if `.object.type` is `tag` (annotated), deref with
   `gh api repos/OWNER/REPO/git/tags/SHA` → `.object.sha`. A branch: the same
   call under `git/ref/heads/BRANCH`. Confirm with
   `gh api repos/OWNER/REPO/commits/SHA`. For `dtolnay/rust-toolchain` pin a
   commit within the history of `master` (the PINS note in
   `rust-embedded.yml` says why).
2. **Read what you are pinning**: `gh api repos/OWNER/REPO/compare/OLD...NEW`.
   A pin is a review of one exact commit.
3. Replace the SHA and the version comment on the `uses:` line — one action
   per commit.
4. gitleaks binary: `VERSION`, then `TGZ_SHA256` = the `linux_x64` line of the
   release's `gitleaks_<ver>_checksums.txt`, cross-checked against
   `gh api repos/gitleaks/gitleaks/releases/tags/v<ver> --jq '.assets[] | "\(.name) \(.digest)"'`;
   the step name's version. Fallback image digest, without Docker:
   ```sh
   TOKEN=$(curl -s 'https://auth.docker.io/token?service=registry.docker.io&scope=repository:zricethezav/gitleaks:pull' | jq -r .token)
   curl -sI -H "Authorization: Bearer $TOKEN" \
        -H 'Accept: application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json' \
        https://registry-1.docker.io/v2/zricethezav/gitleaks/manifests/v<ver> | grep -i docker-content-digest
   ```
   (keep the tag in the comment above `IMAGE`).
5. Run `python3 -m unittest -v tests/test_workflows.py` (and `actionlint` on
   each workflow if it is installed). `KNOWN_THIRD_PARTY_USES` in the test
   counts the active `uses:` lines — raise it when a step is added.

Automated pin updates (Dependabot or Renovate on this repository) are how
immutability avoids becoming staleness; they are not enabled here — the
owner's call, tracked in issue #4.

### Rollback

- **A pin bump is one commit.** `git revert <sha>` restores the previous pin;
  name the old SHA in the revert message. Callers pinned to a SHA of this
  repository noticed nothing either way.
- **A gitleaks verification failure is an INSTALL failure, not a leak
  finding.** Never bypass it: revert to the previous pin or bump past the
  bad release. The Docker fallback is tried automatically.
- **A caller backing out** moves its own `uses:` SHA back to the commit it
  was on. Nothing in this repository can force a move on a pinned caller —
  which is the point of pinning.

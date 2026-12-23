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
- `gitleaks-org.toml` — org secret rules layered under every caller's config (see "Org rules")
- `gitleaks-selftest.yml` — runs `gitleaks.yml` on this repository, the way a caller does (see "Org rules")

## Org rules

`gitleaks.yml` scans every caller with three layers: the default gitleaks rules,
then `gitleaks-org.toml` (this repository), then the caller's own `.gitleaks.toml`
when it has one. The default layer is the caller's to switch on: its config must
start with `[extend]` / `useDefault = true`. Without it gitleaks runs that config
alone — its own rules, or none: a config that holds only allowlists reports 0
findings no matter what the repository contains. The run says so: a repository
config that extends nothing gets a warning, and the scan goes on.

`gitleaks-selftest.yml` gives every change to the workflow or the org rules one
real run: it calls the workflow on this repository, on a pull request, on a push
to `main`, and by hand (`workflow_dispatch`).

The org rules close three gaps of the default set: a value on a
Markdown `**NAME:** value` line, an UPPER_CASE name such as `COCO_SEED_HEX` followed
by long hex, and a key in an HTML input attribute. A caller's allowlists keep applying.

A name that says it is public is taken at its word: a finding whose own name is
`PUBKEY` or `PUBLIC KEY` (with or without the underscore) is let through by the hex rule.
This engine (RE2) has no lookbehind or lookahead, so the rule cannot say "not PUB"
inside its pattern: it is an allowlist on the finding's own match, and a `PUBKEY`
mentioned elsewhere on a line lets nothing through.

When a default rule and an org rule match the same value, gitleaks 8.30.1 reports it once, under the
org rule's id: a line that used to show `generic-api-key` may now show `named-hex-secret`. It is the
same finding on the same line; nothing that was reported stops being reported.

A fingerprint in a caller's `.gitleaksignore` carries that id too (`commit:file:rule:line`). So a line
the caller exempted under a default rule's id comes back under the org rule's id — measured on a
caller: a clean full-history scan, ten lines again, all of them already exempted. A caller with an
ignore file lists those lines again, before or with the change that brings the org rules in. To find
them, run the composed scan on the caller's default branch and compare by commit, file and line.

- Opt one caller out: `with: ruleset: default`.
- Run the same scan locally, by hand. Download `gitleaks-org.toml`, then
  `gitleaks dir . --config gitleaks-org.toml` (no repository config). With a
  `.gitleaks.toml`, for that run, point it at the file *instead of*
  `useDefault = true`: `[extend]` / `path = "<path to gitleaks-org.toml>"` (gitleaks
  8.30.1 refuses a config that sets both, and this file already switches the default
  set on). Do not commit that `path`: in CI the workflow composes the layers itself.
- Two things gitleaks does on its own (8.30.1): without `--config` it loads the
  `.gitleaks.toml` of the directory it scans, and it always loads that directory's
  `.gitleaksignore`. A scan that should see the raw history runs somewhere else, or
  names a config explicitly.
- A finding on a test fixture goes into the caller's `.gitleaksignore` with its
  reason; a finding on a real value means rotate first, then remove.
- Changing a rule here changes every caller at once (they pin `@main`): measure
  first and list the affected repositories in the pull request.

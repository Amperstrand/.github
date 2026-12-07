# Amperstrand/.github

Org-level REUSABLE WORKFLOWS only. GitHub requires org workflows to live
here (consumed via `uses: Amperstrand/.github/...`).

All other ops content — tooling, practice docs, lessons, session
blueprints — lives in [Amperstrand/amperstrand-ops](../amperstrand-ops)
(the single ops home).

## Workflows

- `rust-embedded.yml` — shared embedded Rust CI (from amp-embedded-common)
- `gitleaks.yml` — org-wide secret scanning (pinned binary, full history)
- `gitleaks-org.toml` — org secret rules layered under every caller's config (see "Org rules")

## Org rules

`gitleaks.yml` scans every caller with three layers: the default gitleaks rules,
then `gitleaks-org.toml` (this repository), then the caller's own `.gitleaks.toml`
when it has one. The default layer is the caller's to switch on: its config must
start with `[extend]` / `useDefault = true`. Without it gitleaks runs that config
alone — its own rules, or none: a config that holds only allowlists reports 0
findings no matter what the repository contains.

The org rules close three gaps of the default set: a value on a
Markdown `**NAME:** value` line, an UPPER_CASE name such as `COCO_SEED_HEX` followed
by long hex, and a key in an HTML input attribute. A caller's allowlists keep applying.

- Opt one caller out: `with: ruleset: default`.
- Run the same scan locally, by hand. Download `gitleaks-org.toml`, then
  `gitleaks dir . --config gitleaks-org.toml` (no repository config). With a
  `.gitleaks.toml`, for that run, point it at the file *instead of*
  `useDefault = true`: `[extend]` / `path = "<path to gitleaks-org.toml>"` (gitleaks
  8.30.1 refuses a config that sets both, and this file already switches the default
  set on). Do not commit that `path`: in CI the workflow composes the layers itself.
- A finding on a test fixture goes into the caller's `.gitleaksignore` with its
  reason; a finding on a real value means rotate first, then remove.
- Changing a rule here changes every caller at once (they pin `@main`): measure
  first and list the affected repositories in the pull request.

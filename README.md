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

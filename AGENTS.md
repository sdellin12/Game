## Agent skills

### Issue tracker

Issues are tracked in GitHub Issues for `sdellin12/Game` via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Default triage labels (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout (`GLOSSARY.md` and `docs/adr/` at the repo root). See `docs/agents/domain.md`.

### Multi-agent handoff & review (Antigravity ↔ Codex)

Both Antigravity and Codex work on this repo via GitHub Issues/PRs. Claim an unblocked issue with `in-progress:<agent>` on its own branch before coding, hand off PRs with `needs-review` for cross-agent review (author ≠ reviewer), and **never bikeshed or nitpick** — block only on real bugs, spec/ADR/glossary violations, or failing tests. Use Matt Pocock's engineering skills where applicable and keep token usage lean. See `docs/agents/multi-agent-workflow.md`.

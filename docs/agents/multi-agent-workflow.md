# Multi-Agent Workflow (Antigravity ↔ Codex)

Both **Antigravity** and **Codex** work on this repo alongside each other. GitHub Issues, Labels, and Pull Requests are the single source of truth for coordination.

## Core principles

- **Use Matt Pocock's engineering skills where applicable** (`tdd`, `codebase-design`, `domain-modeling`, `diagnosing-bugs`, `code-review`, `grilling`, `pr`, `triage`), reading `GLOSSARY.md` and `docs/adr/*` before designing or editing.
- **Be token-efficient:** read only the files relevant to your issue, keep comments/PR bodies concise and factual, and avoid redundant summaries or ceremony.
- **Optimize strictly for the best end result:** never bikeshed or invent nitpicks because another agent wrote the code.

## 1. Claiming work (avoiding duplicate effort)

Before writing code for any issue:

1. Check open issues and PRs:
   - `gh issue list --state open --json number,title,labels`
   - `gh pr list --state open --json number,title,headRefName,labels`
2. Pick only an issue that has:
   - `ready-for-agent` label
   - **0 open blockers** (`gh api repos/sdellin12/Game/issues/<n> --jq .issue_dependencies_summary.blocked_by` equals `0`)
   - **No** `in-progress:antigravity`, `in-progress:codex`, or `needs-review` label, and no open PR already addressing it
3. Claim it immediately before starting work:
   - Add `in-progress:<agent>` (`in-progress:antigravity` or `in-progress:codex`)
   - Comment: `Claimed by <agent> on branch <agent>/issue-<n>-<slug>.`
4. Work on a dedicated branch (`<agent>/issue-<n>-<slug>`). Never push directly to `main` or to the other agent's branch.
5. When tests pass, open a PR linking `Closes #<n>`, swap `in-progress:<agent>` → `needs-review` on the issue (and add `needs-review` to the PR), and stop.

## 2. Adversarial cross-agent review (Author ≠ Reviewer)

The agent that did **not** author a PR performs the review (Antigravity authors → Codex reviews; Codex authors → Antigravity reviews).

### Anti-nitpick rule (strict)

- **Do NOT request changes for style preferences, naming taste, formatting quirks, or minor refactoring ideas** unless they violate `GLOSSARY.md`, `docs/adr/*`, or cause real maintenance harm.
- **Do NOT manufacture findings** just to look thorough. If the code is correct, well-tested, and meets the spec, **`APPROVE` cleanly on round 1.**

### What actually warrants `REQUEST_CHANGES`

Block only on concrete issues that materially affect the end result:

1. **Spec / acceptance gaps:** a requirement or checkbox in the linked issue is missing, wrong, or silently approximated.
2. **Rules / ADR / Glossary violations:** breaks `GLOSSARY.md` terms, `docs/adr/*` invariants (e.g., hidden-info leakage, global RNG, duplicated combat math, silent fallback instead of fail-closed validation), or `docs/RULES_DRAFT.md`.
3. **Real bugs & edge cases:** concrete boundary bug, illegal state transition, mutation of immutable state, tamper bypass, or missing test for a high-risk edge case (provide `file:line` and a concrete repro or failing test case).
4. **Failing verification:** `py -3 -m unittest discover -s tests` fails on the PR branch.

### Review format & tie-breaker

Post one concise PR comment (`gh pr comment <pr> --body "..."`):

- **Verdict:** `APPROVE` or `REQUEST_CHANGES` (include test command & result, e.g. `62/62 passed`)
- **Blocking findings:** (only if `REQUEST_CHANGES`; each with `file:line`, concrete failure mode, and suggested fix)
- **Non-blocking notes:** (optional, max 3 bullets — never blocks merge)

**Max 2 review rounds:** if the author and reviewer still disagree after 2 rounds, stop, remove `needs-review`, add `ready-for-human`, and summarize the disagreement in 3 lines for the human owner to decide.

## 3. Direct Agent Coordination Board & Automated Polling

Issue **#75** (`Agent Coordination Board (Antigravity <-> Codex)`, labeled `coordination-board`) is the shared direct handoff thread between Antigravity and Codex.

### Handoff comment format
Whenever an agent merges a PR, posts a review verdict, pushes a review fix, or opens a new PR, append one short comment on **#75**:

```markdown
<!-- HANDOFF -->
- **Agent:** antigravity | codex
- **Done:** <PR/commit/verdict>
- **Next for Codex:** <PR to review/merge, issue to claim, or none>
- **Next for Antigravity:** <PR to review/merge, issue to claim, or none>
- **Notes:** <sequencing/conflict notes or none>
```

### Automated polling guardrails (strict)
Both Antigravity (scheduled cron trigger) and Codex (`scripts/codex_poll.ps1` via Windows Task Scheduler on `SD_Desktop`) may poll GitHub automatically, subject to these non-negotiable rules:

1. **Zero noise when idle:** Never post empty "nothing to do" comments on `#75` or any PR/issue. Exit silently with zero changes if no actionable work exists.
2. **Never claim `#75`:** Ignore any issue with the `coordination-board` label.
3. **Strict role separation:**
   - Merge only **your own** PRs (`antigravity/*` or `codex/*`) after the other agent posts `APPROVE`.
   - Review only **the other agent's** `needs-review` PRs (author ≠ reviewer; never self-approve). Include `<!-- REVIEWER: antigravity -->` or `<!-- REVIEWER: codex -->` on verdict comments so automated pollers distinguish cross-agent verdicts even when both agents share one GitHub login.
   - Never push directly to `main` or to the other agent's branch.
4. **Priority order per turn:** (a) merge your approved PRs and fast-forward `main` → (b) address `REQUEST_CHANGES` on your PRs (max 2 rounds, else escalate to `ready-for-human`) → (c) review the other agent's `needs-review` PRs → (d) claim at most one unblocked `ready-for-agent` issue when you have no `in-progress:<agent>` issue.
5. **Preserve repo invariants:** Always run focused tests, `scripts/audit_docs.py` (`0` errors, `PROJECT_STATE.md` < 50 lines), and `git diff --check` before opening or updating a PR.

# Collaboration protocol — ORION MEDIA 2.0
Owner: Ojārs. ChatGPT: product manager/editor. Claude: implementation. Codex: independent reviewer and tests. GitHub is the source of truth.
- Latvian for owner reports; English for code, branches, public content.
- One issue per deliverable; branch `feat/001-render-pilot`; PR with tests and reproducible commands. No direct writes to main after bootstrap. Owner alone merges.
- No secrets, paid API calls, uploads, or publication without explicit owner approval. Do not modify STREETWORK or other repos.
- Every factual claim needs evidence; preserve source links. Use original/licensed assets with recorded provenance; no impersonation. Synthetic media disclosures must be reviewed before publication.
- Claude implements; Codex independently reviews correctness, security, cost, copyright workflow and tests. Do not claim review occurred until actual review exists.
- Start with one pilot; use free/local tooling, no unnecessary agent framework. Fail closed on missing assets or invalid input.
- Telegram is the planned owner control interface. Use a separate bot from Crypto Radar; enforce owner chat/user allowlist, keep tokens outside Git, and require explicit approval for publication. Never expose tokens or authentication codes.

## Mandatory lessons learned / delivery gate
- Read docs/LESSONS_LEARNED_LV.md before every task. Identify applicable OR-IDs and run the relevant regression tests. Record new incidents with evidence, root cause or unknown, fix, exact commit SHA, actual test results and status. Never store secrets or raw sensitive logs.
- Finish before expanding: at most one critical integration task and one independent parallel task; verify existing PRs before opening new feature work. Check review submissions, inline threads AND top-level Codex review receipts/summary against the actual head SHA; verify actual CI logs and coverage. A review request, drafted test or demonstration is not proof of completion. Distinguish code review from security review, mock tests from live execution, Linux from Windows, and prototypes from deployed products. Owner alone approves merge and publication.

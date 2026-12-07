# Research gaps implementation 1 — Exact evidence quotes and dispute records

This release extends the Local Reasoning Core. It addresses parts of S01, S03,
S07, S08 and S09 from the research plan. It does **not** close those gaps or prove
a research improvement. The approved dark design is retained.

## What changed

- Every newly accepted council citation requires one exact 8–180 character quote
  from its supplied passage. Case, Unicode, punctuation and whitespace must match.
- Quotes store source/document/version IDs, page and end-exclusive Unicode offsets.
  If text occurs more than once, the recorded span is explicitly the first match.
- Missing, fabricated, duplicate or misattributed quotations are rejected before
  an argument is accepted. There are still at most two structural validation attempts.
  Rejected responses and reason codes remain in the existing hash-linked audit.
  “Quarantined” means excluded from accepted arguments, not a separate security sandbox.
- A matching quote **does not establish relevance, entailment, source authenticity
  or the truth of the conclusion**. Those flags remain false. The backend deliberately
  accepts the possibility that a model can misinterpret a genuine quote; this is a
  separate research gap requiring a support assessor and human-labelled evaluation.
- Same-file SHA-256 groups identify identical original bytes across evidence
  passages. They do not establish that other files are independent sources.
- Consensus now considers all six recorded positions, including moderator and
  synthesis. Opposing positions produce `contested`; any uncertainty without an
  opposing pair produces `unresolved`; only uniform substantive positions produce
  `agreed`. Agreement is still not proof or calibrated probability.
- Conflicts/uncertainty receive persisted dispute records, participant argument
  references, unresolved status and a null resolution. These are model-position
  signals, not verified factual contradictions. A later jury cannot erase a conflict.
- The evidence graph includes unresolved issue nodes without adding cycles. UI
  disclosures and Markdown export expose quote checks and unresolved participants.

## Compatibility

No new dependencies, model downloads, database tables or schema migrations are
needed beyond the Local Reasoning Core migration `0005_intelligence`.
New result data fits the existing JSON storage and audit. Old runs replay/export
unchanged; missing quote/dispute fields are shown as not recorded, not backfilled.
The single-agent baseline API is deliberately unchanged for controlled comparisons.
Council model prompt version is `council-v2-exact-quotes`.

New read endpoint:

`GET /api/v1/sessions/{session_id}/council-runs/{run_id}/disputes`

The response distinguishes historical unassessed runs from assessed runs with no
disputes. Session ownership and completed-result checks match the existing graph API.

## Installation on Windows

Stop the frontend and backend with Ctrl+C; leave Ollama open. Put the ZIP in
`C:\1_PLACEMENT\FINAL PROJECTS\chanakya`. Extract it to a temporary directory and
run `Install-EvidenceDisputes.ps1` as shown in START_HERE.md in the ZIP.

The installer supports Integration 5, Increment 6 or the Local Reasoning Core.
It checks a cumulative patch before applying it, preserves local source differences
by refusing conflicts, backs up source files and the configured SQLite database,
and runs migrations/tests/build. It never resets source, deletes the database,
stages changes, commits, pushes, or changes artwork/CSS readability fixes.

If a patch check fails, inspect Git status and the error instead of forcing it.
The source backup directory is printed. Database backup uses SQLite's backup API.
Windows execution itself is not exercised in the preparation environment.

## Live laptop check

Start backend and frontend using the existing commands. In a separate terminal:

```powershell
cd "C:\1_PLACEMENT\FINAL PROJECTS\chanakya\backend"
Unblock-File -LiteralPath .\scripts\smoke-evidence-disputes.ps1
.\scripts\smoke-evidence-disputes.ps1
```

This creates a labelled synthetic decision, uploads a test policy, invokes all six
real local-model roles, checks quotations, saved disputes, audit and idempotent replay.
It prints actual model positions for manual assessment. It does not manufacture a
conflict or pretend to test attack resistance using a synthetic successful response.
If Qwen omits/misquotes evidence, the run fails explicitly; share its error and audit
instead of bypassing the gate. The 4096 context and 384 output default remain bounded.

The five existing live tests also remain opt-in. Stop the backend before running
pytest live tests, because tests start an application with recovery of interrupted runs.

## Evaluation and remaining work

Automated tests cover fabricated quotes, wrong alias, duplication, whitespace/case
changes, Unicode offsets, unsupported inference with a genuine quote, repair,
quarantine, failed-run exports, ownership, restart/replay and historical records.
Controlled responses test protocol behavior, not Qwen reasoning quality.

Next: model-assisted support/contradiction assessment explicitly labelled unverified;
contextual source metadata; evidence-linked revisions and actual dispute resolution;
adaptive role/retrieval/stopping policy; calibrated abstention where data permits;
external connectors with network restrictions; broader adversarial and research
benchmarks. No improvement percentage, broad attack defence or novelty is established.

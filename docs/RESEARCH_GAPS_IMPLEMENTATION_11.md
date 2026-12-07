# Research gaps implementation — Increment 11

This update builds on the user's uploaded Increment 10 backend/source, including the scoped Qwen schema fix. It adds an opt-in adaptive investigation without replacing the fixed six-role council, saved-answer APIs, existing data or approved dark interface.

## Scope and evidence of completion

**Implemented mechanisms do not establish that a research gap has been solved.** Real Qwen operation, human semantic assessment, calibrated performance and held-out research comparisons remain separate validation tasks. No benchmark gain, regulated-domain reliability or independently verified factual support is claimed.

| Gap | Working implementation | Boundary / next validation |
|---|---|---|
| G01 Problem understanding | Versioned per-hypothesis task plan, subquestions, dependencies, brief constraints, type-specific requirements; missing comparative/normative objective triggers clarification. Existing Planner/adoption remains. | The adaptive runner investigates one adopted hypothesis at a time; it does not automatically solve every subproblem of an arbitrary complex brief. Validate task usefulness with reviewers. |
| G02 Evidence retrieval | Existing lexical/embedding hybrid search retained; snapshots; exact-file/text duplicate detection and near-duplicate candidates; explicit-consent Crossref discovery. | Crossref returns bibliographic metadata, not verified full-text evidence. Obtain permitted full text and upload it. Additional domain repositories require configured access and provider adapters. Duplicate detection is heuristic, not a proof of independence. |
| G03 Factual support | Separate schema-constrained model assessment per passage: supports/contradicts/insufficient/irrelevant, exact quote, rationale and scope; persistent human corrections. | The same Qwen model is the assessor. Labels are machine judgments, not independent verification. Human-labelled entailment evaluation remains required. |
| G04 Agent diversity | Domain-specific source/method profiles for all six named domains plus custom/cross-domain; profiles enter actual prompts. | Roles share model weights. Alternative local model experiments and domain-qualified reviewers are not supplied by this update. |
| G05 Unsupported agreement | Peer-blind initial drafts; immutable before/after argument lineage; revision reasons and evidence/assumption basis; identity cues removed from jury peer arguments. | An explicit rationale is not proof that a revision is correct. Measure unsupported convergence and correct-to-incorrect changes. |
| G06 Disagreements | Preserve all positions; disputes survive synthesis and revisions; human resolution/reopen overlays require evidence or a corrected assumption and use optimistic revisions. | Human identity is unauthenticated in this single-user local prototype. Review overlays do not rewrite original recommendations. Re-run for a new model conclusion. |
| G07 Adaptive control | Recorded rules choose challenge, retrieval, revision or evaluation from support assessments, initial positions and budget; fixed endpoint retained as baseline. | One bounded revision and at most one actual extra retrieval in this policy. It is not an unrestricted autonomous research system or a learned router. |
| G08 Jury evaluation | Type-specific rubric enters jury prompt; accessible rationale and criteria; reversed-order experiment option; peer role names removed from jury inputs. | No validated numeric argument-quality score or fairness guarantee. Jury outputs still require blinded human comparison and perturbation experiments. |
| G09 Uncertainty | Separate support, agreement, probability and preference; conservative abstention; existing conditional human-model Bayes/VoI retained; offline Brier, reliability, isotonic calibration and risk–coverage utilities. | Calibration needs meaningful binary predictions, labelled family-separated calibration/test data and adequate sample sizes. No automatic confidence percentage is enabled. |
| G10 Resources | Call/token/time/retrieval ceilings, counted repairs, conservative reservations for missing telemetry, actual usage where reported, evidence-saturation stopping. | Resource exhaustion yields an unresolved/abstaining result, not consensus. Formal VoI remains conditional on justified human assumptions; evidence-gain stopping is explicitly heuristic. |
| G11 Provenance | Plans, model identity, request schemas, support assessments, arguments, revisions, policy actions and stop events persist; assessment/revision graph edges; hash-linked review history; enriched Markdown export. | Local chains can be rewritten by a database owner. External audit anchoring is optional and not configured. |
| G12 Adversarial boundaries | Strict schemas, aliases, exact-quote gate and quarantine retained; only moderator can request retrieval; fixed-host HTTPS metadata connector, redirects blocked, time/size/rate limits and explicit consent. | No tool executes arbitrary source instructions. No public/multi-user access is added. Prompt injection can still influence model content; adversarial effectiveness must be measured. |
| G13 Decision usefulness | Supporting/opposing assessments, alternatives/criteria, assumptions, disputes, abstention, revision conditions, next steps and review controls appear in the real workspace and exports. | Alternatives/criteria are recorded inputs; a utility ranking is not automatically invented. Existing manual option comparison remains separate. Human authority is retained. |
| G14 Evaluation | Four-baseline collector, repeat/randomised ordering, ablations, 12 development pilot fixtures, family leakage checks, anonymised review forms and descriptive scoring. | Pilot fixtures are not held-out research evidence. Full dataset annotation, representative domain/language coverage, sample-size selection and actual experiment results remain required. |

## Execution policy

`POST /api/v1/sessions/{session_id}/investigations` accepts the council identifiers plus optional limits and feature flags. The UI selects this policy by default for a new investigation; fixed council remains selectable.

1. Resolve and save exact brief/hypothesis/evidence versions; build a typed plan.
2. Assess each initially supplied passage against the exact claim using real configured model calls.
3. Save two initial specialist drafts without peer conclusions.
4. If assessments and drafts align, skip redundant debate and proceed to jury/synthesis. Conflicts or insufficiency trigger challenge and moderation.
5. A moderator may request one search inside the selected documents. New passages are assessed; a no-gain search stops repetition.
6. Where warranted, record a domain revision with its explicit reason and cited evidence or corrected assumption.
7. Jury and synthesizer produce advisory outputs under the type-specific rubric.
8. Preserve disagreements. Abstain on incomplete evidence, disagreement, unsupported synthesis direction or exhausted resources.
9. Save the actual result, usage, provenance graph and controller decisions. Replay with the exact idempotency key issues no extra inference.

Default limits: 12 attempted model calls including repairs, 24,000 accounted tokens, 480 seconds and one additional retrieval. UTF-8 byte reservations are conservative and may stop a run before its nominal token limit. Context overflow is rejected; content is never silently truncated.

## Human review

`GET/POST .../council-runs/{run_id}/reviews` exposes an append-only overlay with optimistic review revisions and idempotency. Supported kinds are source context, support correction, dispute resolution/reopen and decision review. Cross-session references and stale brief reviews are rejected. Prior records remain accessible. The local API has no authenticated reviewer identity; a submitted review is labelled accordingly.

## Installation and running on Windows

Keep Ollama running with `qwen2.5:3b` installed. Optional existing hybrid search also needs the configured embedding model. This package adds no backend inference dependency.

1. Stop the Chanakya frontend and backend terminals; keep unrelated projects running.
2. Extract the update outside the project. Run the supplied `apply_update.py --project <project path>` using the existing backend Python. It checks the supplied source baseline before writing, backs up affected files outside the project and preserves `.env`, SQLite data, virtual environments and assets. If a modified file differs from the supplied baseline, it stops before changing anything.
3. From the project root:

```powershell
.\backend\.venv\Scripts\python.exe -m pytest backend\tests -q -m "not live"
npm.cmd test
npm.cmd run build
```

Terminal 1 (project root):

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_local.py
```

This migrates the database, binds an OS-assigned loopback socket and records its actual port in `.chanakya-runtime.json`. It imports this project's app explicitly and does not stop another project's server. It intentionally does not enable reload; restart this terminal after backend edits.

Terminal 2 (project root):

```powershell
npm.cmd exec -- vite --config vite.research.config.ts
```

Open `http://127.0.0.1:5174`. If 5174 is occupied, stop the old **Chanakya** Vite terminal and retry. The new config uses the launcher file and refuses a missing/invalid runtime identity instead of guessing ports. The original `vite.config.ts` remains unchanged because the current local root configuration was not supplied.

Terminal 3 (project root, genuine local model check):

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\smoke_adaptive.py
```

Inspect the printed semantic relationship and recommendation manually. A successful operation is not independent factual verification. The smoke check saves its session/run/head under ignored `backend/data/adaptive-smoke-check.json`. Restart the backend; use the new recorded port to retrieve that exact saved run and verify its audit head. Model failure outputs remain in the audit history.

## Experiments

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\evaluate_gaps.py --output .\backend\benchmark-results\pilot.jsonl --variants direct rag fixed adaptive --repeats 1
.\backend\.venv\Scripts\python.exe .\backend\scripts\evaluate_gaps.py --output .\backend\benchmark-results\ablations.jsonl --variants adaptive without-support without-independent-drafts without-stopping without-revision --repeats 1
.\backend\.venv\Scripts\python.exe .\backend\scripts\review_experiments.py prepare --input .\backend\benchmark-results\pilot.jsonl --output .\backend\benchmark-results\review.json
# Reviewers fill the boolean labels; keep review.key.json hidden from them.
.\backend\.venv\Scripts\python.exe .\backend\scripts\review_experiments.py score --input .\backend\benchmark-results\review.json --output .\backend\benchmark-results\summary.json
```

These can take many real model calls. Each output file must be new; collectors flush completed/failure records without replacing earlier results. Direct inference intentionally receives no retrieved evidence. RAG, fixed and adaptive variants share the same snapshot for a paired case/repeat; extra retrieval is disabled in these baseline comparisons. Fixed and adaptive policies have different call structures, so report actual use alongside quality rather than describing them as equal-compute. The without-support ablation conservatively abstains because adoption checks lack support labels; interpret its coverage loss accordingly.

`jury_order: "reversed"` on an investigation request supports an order-sensitivity experiment. Pair it with chronological requests under identical evidence. No sensitivity result is claimed here.

Offline calibration input is a JSON object with `calibration` and `test` arrays. Each row supplies `probability` (a justified binary-target probability, not role vote share), binary integer `label` and `family`. Shared families across splits are rejected. Run `calibrate_research.py --data <file> --output <new file>`; it does not change live council probabilities.

## Validation record

Validation: 263 backend tests passed (five live tests deselected); 27 frontend tests passed; production build passed. The actual launcher, migrated health response and Vite proxy were checked together over HTTP.

Software tests use mocked provider responses; they establish application behaviour, not model accuracy. Full local-model and held-out performance runs have not been performed in this environment. Existing pinned requirements were preserved; the execution environment resolved FastAPI 0.141.1, Pydantic 2.13.4, SQLAlchemy 2.0.59 and Alembic 1.20.1 from the compatible requirements.in ranges. Retest with the user's existing pinned environment.

Browser rendering could not be verified: the available Chromium wrapper lacked its executable, and the browser download returned HTTP 403. Static rendering checks and production compilation cover the added UI, but do not replace a real browser/responsiveness check.

Crossref API reference: https://www.crossref.org/documentation/retrieve-metadata/rest-api/ . The connector uses only `https://api.crossref.org/works`, requests a bounded set of metadata fields, rejects redirects and does not fetch returned DOI URLs.

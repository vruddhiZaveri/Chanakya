# Chanakya — Local Reasoning Core (stages 7–10, with cumulative Planner support)

This package implements the next functional stages of the agreed plan. It preserves the approved dark interface, existing documents, decisions, answers, manual option comparison and imported-output views. It does not deploy the hosted Site or push your repository.

## Delivered scope

| Stage | Implemented behavior |
| --- | --- |
| Planner | Existing local typed proposal/clarification and explicit adoption, now accessible in Research |
| Retrieval | Keyword search or real local embeddings + BM25/cosine reciprocal-rank fusion |
| C-DAG | Persisted evidence → argument → claim DAG; identifiers, citations and acyclicity checked |
| Council | Typed evidence/evaluation policies feed six sequential real role calls: evidence specialist, domain specialist, refuter, moderator, jury, synthesizer |
| Additional evidence | At most one moderator-requested lexical search within initially selected documents |
| Jury | Cited qualitative assessment; no invented evidence strength or confidence |
| Probability | Exact binary Bayes calculation only when a human supplies an explicit model |
| VoI | Binary-signal expected value of sample information, utility and cost, conditional on supplied assumptions |
| Consensus | Agreed / contested / unresolved from recorded positions, with jury disagreement preserved |
| Final output | Advisory synthesis, transcript, cited passages, limitations and Markdown export |
| Audit | Canonical SHA-256-linked council execution events, verification and exportable head |
| Frontend | Real saved session views for Deliberate, Evaluate, Consensus and Decide; baseline remains available |

This is a bounded **local-document reasoning release**, not proof that the whole research problem is solved. Automatic internet search and medical/legal/financial database connectors remain unimplemented. Source authenticity and semantic support are not verified. No user authentication, multi-user service, calibrated confidence, unlimited autonomous debate, causal identification, external audit anchoring or demonstrated accuracy improvement is claimed.

## Install

1. Stop the backend and frontend. Keep your files and private .env. Do not delete the database.
2. Download `Chanakya_Local_Reasoning_Core.zip` into the project root.
3. Extract to a temporary folder and run the supplied installer as shown below.

```powershell
cd "C:\1_PLACEMENT\FINAL PROJECTS\chanakya"
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$extractPath = Join-Path $env:TEMP ("chanakya-core-" + [guid]::NewGuid().ToString("N"))
Expand-Archive -LiteralPath ".\Chanakya_Local_Reasoning_Core.zip" -DestinationPath $extractPath
Unblock-File -LiteralPath "$extractPath\Install-LocalReasoning.ps1"
& "$extractPath\Install-LocalReasoning.ps1" -ProjectPath $PWD.Path
```

The installer checks the patch, creates a work branch, backs up the configured SQLite database using SQLite's backup API, migrates to `0005_intelligence`, and runs backend/frontend tests plus a production build. It chooses a cumulative patch from Integration 5 if Planner files are absent, otherwise the Increment 6 patch. It refuses patch conflicts; it never resets changes. ZIP downloads and existing untracked artwork backups are not staged.

The starting supported baselines are the integrated backend including commit `a2396de`, or the delivered Increment 6 source. Current uncommitted CSS readability fixes are preserved because `src/backend-ui.css` is not changed by either patch. If installation was already applied, the installer skips reapplication and reruns checks. If a previous attempt partly applied source, inspect Git status and the check error rather than forcing another patch.

Expected checks: **209 non-live backend tests pass; 5 live tests deselected. 24 frontend tests pass; production build succeeds.** The existing Starlette/httpx deprecation warning is not a test failure. These are preparation-environment results, not a claim that Windows or the local models were exercised here.

## Local models and actual laptop verification

Keep `qwen2.5:3b`. Hybrid retrieval additionally needs the embedding-only model:

```powershell
ollama pull nomic-embed-text:latest
```

No cloud key, extra pip package, CUDA package or vector database is introduced. The backend requests CPU execution for embeddings to avoid occupying the Qwen GPU allocation. Actual device allocation is not attested by the API. Keyword retrieval and the council can run without this embedding model; hybrid requests fail explicitly if it is unavailable. The backend never downloads weights automatically.

With the backend stopped (the tests start their own single-process application), run from backend:

```powershell
cd "C:\1_PLACEMENT\FINAL PROJECTS\chanakya\backend"
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$env:CHANAKYA_RUN_LIVE_TESTS = "1"
$env:CHANAKYA_RUN_EMBED_TESTS = "1"
try {
    .\.venv\Scripts\python.exe -m pytest -q -m live -s
}
finally {
    Remove-Item Env:CHANAKYA_RUN_LIVE_TESTS -ErrorAction SilentlyContinue
    Remove-Item Env:CHANAKYA_RUN_EMBED_TESTS -ErrorAction SilentlyContinue
}
```

There are five opt-in checks: supplied-source answer, saved-document answer, Planner, full council/audit, and local hybrid retrieval. They print genuine model outputs for manual review. If the small model fails a schema or context check, report the error; do not substitute a fixture or increase success claims. They create clearly synthetic local records.

## Run the website

Backend terminal:

```powershell
cd "C:\1_PLACEMENT\FINAL PROJECTS\chanakya\backend"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --no-access-log
```

Frontend terminal:

```powershell
cd "C:\1_PLACEMENT\FINAL PROJECTS\chanakya"
npm.cmd run dev
```

Open http://localhost:5174/. Use one backend process/worker. Do not start live pytest or a second backend against the same database while this server runs: startup recovery intentionally marks abandoned runs interrupted.

## Complete browser walkthrough

1. Start a New Decision: `Is full deployment approved?`, with Custom / Education as appropriate.
2. Save the brief through Begin Research.
3. Generate an investigation plan. Read the actual provisional claim, type and clarification questions. If clarification is returned, refine context and plan again. Do not treat a positive claim as an approval.
4. Adopt a usable proposal. Adoption saves a `proposed` hypothesis, not verified evidence.
5. Upload a TXT file containing: `Only a library pilot is approved. Full deployment is not approved.`
6. Choose keyword or hybrid retrieval and retrieve evidence. This view returns at most two passages so the council stays within the 4096 context budget. Existing stored snapshots with three passages should be retrieved again with this new control.
7. Inspect the exact stored passage, then choose Continue to council.
8. Select the hypothesis and Run local council. Actual accepted outputs appear as calls finish. A typical short case should be much faster than the eight-minute total cap, but no laptop timing is promised.
9. Open Evaluate to inspect the jury, evidence graph and any explicit probability model result. Without such a model, probability correctly remains not assessed. The manual option matrix remains separately accessible; utility ratings are not truth probabilities.
10. Open Consensus to inspect recorded role positions and contested/unresolved status.
11. Open Decide to review the advisory brief and cited sources. Export it and retain the audit head outside the database if useful.
12. Restart the backend and reopen the saved run link. Reloading never repeats inference automatically.

The previous single-agent cited answer is preserved as a separate baseline in Research. It does not silently become a council answer. The original manual/imported pages remain available without a server session; server session links now open real saved council views.

## Runtime bounds and research honesty

- One shared capacity lock across Planner, baseline, saved answers, hybrid embeddings and council execution. A conflicting operation returns 429.
- Qwen context 4096 / output 384 by default; compact arguments have an explicit 180-character bound. Full selected passages and the full brief are sent. Oversized prompts are rejected, not silently truncated.
- The council runs six distinct calls with role-specific instructions using the same weights. The second specialist does not see the first specialist's argument. Subsequent roles see a labelled window of up to three prior arguments, not an unlimited transcript. Every complete accepted output remains stored.
- These roles remain correlated. Repeated agreement does not represent independent expert corroboration.
- Each role has at most two structural-validation attempts and the configured per-call deadline. The council has an eight-minute total inference budget. No background queue or automatic restart is claimed.
- One or two initial passages; at most one extra passage and one extra retrieval. The extra search is explicitly lexical, even if initial retrieval was hybrid. It searches only initially selected documents. Duplicate evidence is not counted again.
- A moderator's request can trigger this bounded search. If a supplied VoI model has nonpositive net value, it stops that optional search under those assumptions. Without a quantified model, the moderator/budget policy governs retrieval and no numerical VoI is fabricated.
- Missing evidence, invalid references, truncated output, timeout, stale revision and process interruption never produce a fabricated completed report. Accepted outputs remain in the audit trail even if a later role fails.
- A new request UUID means a deliberate new run. The same UUID replays historical running/completed/failed/interrupted state without a second execution. Reusing it for different inputs is rejected.
- Disagreement among the first two specialists/refuter yields contested status; uncertainty yields unresolved status, and a conflicting or uncertain jury can weaken apparent agreement. This is an explicit status policy, not a calibrated consensus probability.
- Citation checks enforce supplied evidence aliases E1/E2/E3. They do not prove factual entailment. Source hashes identify original bytes, not source truth.
- The C-DAG stores evidence-to-argument and argument-to-claim relationships and checks acyclicity. It is not a learned causal graph or an identified causal model.
- The local hash chain covers initial context, actual model requests/schemas/configuration, received model envelopes, rejected/accepted outputs, extra retrieval, information checks and final state. Provider failures leave their recorded error code and attempted request; an invalid protocol envelope may not have a valid raw response to archive.
- Verification compares canonical event hashes and run input/final data. A database owner can rewrite a full chain and its head; an independently retained head improves detection. No external timestamp authority or blockchain is connected.
- The website remains dark-only. No artwork replacements or visual redesign are part of this package.

## API additions

Prefix: `/api/v1/sessions/{session_id}`.

| Method and path | Purpose |
| --- | --- |
| POST /evidence/retrieve | mode lexical or hybrid; query, expected_session_revision, document_ids, limit 1–3 |
| POST /council-runs | Run/replay a bounded council for a saved hypothesis and evidence snapshot |
| GET /council-runs | Paginated run history; limit <=10 |
| GET /council-runs/{id} | Persisted inputs, status, result/error |
| GET /council-runs/{id}/events | Actual canonical hash-linked execution events |
| GET /council-runs/{id}/verify | Verify chain; optional expected_head to compare an exported anchor |
| GET /council-runs/{id}/graph | Completed evidence/argument/claim DAG |
| GET /council-runs/{id}/report | Markdown export with transcript and sources |

Example council request (replace IDs with real session-owned records):

```json
{
  "expected_session_revision": 1,
  "snapshot_id": "UUID",
  "hypothesis_id": "UUID",
  "idempotency_key": "NEW UUID",
  "allow_one_additional_retrieval": true
}
```

The hypothesis version and retrieval snapshot must match the current brief revision. A typed Planner proposal must first be explicitly adopted, or a hypothesis manually created through the existing API.

## Conditional Bayesian inference and VoI

Quantitative inference is optional via the council API. It supports a single binary hypothesis, one observed evidence event, two actions and a prospective binary signal. It is not a general Bayesian network or an LLM-generated credibility estimator. Factual, predictive and diagnostic types are supported; comparative utility, normative values and causal identification are rejected by this binary evaluator.

Supply `belief_model` in the council request only when you can justify its numbers. For a **synthetic arithmetic demonstration**, not an empirical calibration:

```json
{
  "prior": 0.5,
  "observed_source_id": "ACTUAL SOURCE ID FROM THE SNAPSHOT",
  "likelihood_if_true": 0.1,
  "likelihood_if_false": 0.9,
  "rationale": "Synthetic hypothetical assumptions for testing the arithmetic, not empirically calibrated estimates.",
  "signal_if_true": 0.9,
  "signal_if_false": 0.1,
  "assume_signal_independent_given_hypothesis": true,
  "utility_accept_true": 1,
  "utility_accept_false": -1,
  "utility_reject_true": -1,
  "utility_reject_false": 1,
  "acquisition_cost": 0.1
}
```

All costs and utilities must share a meaningful common unit. Positive/negative signal likelihoods, observed-evidence likelihoods and prior are assumptions supplied by the human. Combining an observation and future signal requires an explicit conditional-independence acknowledgement. The model rationale must explain applicability to the proposed information-gathering action; generic numbers do not justify a real research strategy.

Posterior = prior × P(E|H) / [prior × P(E|H) + (1-prior) × P(E|not H)]. Zero-probability observations are rejected.

Expected value of sample information = probability-weighted best utility after each possible signal, minus the best current utility. Net value subtracts acquisition cost. Branch probabilities and posterior/actions are exposed for inspection. The outcome is labelled `conditional_on_human_model`, with `calibrated:false`.

The final language-model synthesis remains qualitative and does not certify these inputs or convert them into confidence. The UI displays computed results when present; model submission is through Swagger/API in this release.

## Research comparison harness

With the server running, collect baseline and council outputs for four synthetic sanity scenarios:

```powershell
cd "C:\1_PLACEMENT\FINAL PROJECTS\chanakya\backend"
.\.venv\Scripts\python.exe .\scripts\evaluate_research.py --output ".\data\research-run-01.json"
```

The runner creates clearly synthetic sessions, records actual outputs/timings, and leaves human review fields blank. It covers denial, approval, missing evidence and contradictory records. It refuses to overwrite a prior report. It does not manufacture accuracy results. Four scenarios are not a representative benchmark or publication evidence; a broader evaluated dataset, ablations, multiple runs and human review remain required.

## Verification performed here

- 209 backend non-live tests; five opt-in live tests are not run against your machine.
- 24 frontend tests and a successful production build.
- Real Uvicorn/HTTP protocol check with controlled Ollama responses: Planner, adoption, hybrid retrieval, six calls, graph, export, verification, restart and replay.
- Browser check with controlled API fixtures: proposal adoption, retrieval, council submission, saved transcript, jury view, final brief and audit control. QA fixtures are removed from shipping code.
- Two patch baselines are apply-checked and byte-verified before packaging.

Your real Qwen, embedding performance, Windows run and substantive reasoning quality remain laptop checks. This package has not been pushed to GitHub or deployed to the hosted site.

## Save the verified checkpoint

After installation, live checks and browser review pass:

```powershell
cd "C:\1_PLACEMENT\FINAL PROJECTS\chanakya"
git add backend src/intelligence-workspace.tsx src/intelligence-ui.css src/local-api.ts src/server-workspace.tsx src/decision-pages.tsx src/decision-outcomes.tsx src/main.tsx vite.config.ts docs/LOCAL_REASONING_CORE.md docs/BACKEND_INCREMENT_6.md README.md
git --no-pager diff --cached --stat
git commit -m "Implement bounded local reasoning council and evidence graph"
git push -u origin brains/local-reasoning-core
```

Keep private .env, local database files and ZIPs out of commits. Add other existing UI fixes only after reviewing them separately.

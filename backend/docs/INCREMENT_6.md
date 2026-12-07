# Increment 6 — Local typed Planner

## What runs now

A real Ollama call consumes the complete saved brief: query, domain, selected domains, specifications, objective, constraints and success criteria. It proposes one provisional hypothesis and retrieval queries, or asks for clarification. Existing strict hypothesis schemas validate factual, causal, comparative, predictive, diagnostic and normative proposals.

The server then constructs a transparent dependency-ordered investigation plan for specialist → refuter → moderator → jury. These are **planned roles, not executed agent outputs**. Routing policy is deterministic, versioned and visible. Planning does not read uploaded documents, retrieve evidence, determine approval, execute debate, or generate a final recommendation.

The approved UI remains unchanged. Use Swagger at http://127.0.0.1:8000/docs or PowerShell for this new backend capability. Existing document research and cited answers remain available in the browser.

## Mapping to the supplied diagrams

| Diagram component | Current implementation |
| --- | --- |
| Query and context | Saved, revisioned decision brief |
| Planner | Local Qwen typed proposal; clarification; planned task dependencies |
| Evidence retrieval | Existing uploaded PDF/TXT/Markdown and lexical retrieval only |
| Semantic/web/domain retrieval | Pending |
| Knowledge graph / C-DAG | Pending; immutable passage snapshots are not a graph |
| Specialist, refuter, moderator | Assigned planned roles only; execution pending |
| Jury / Bayesian belief updates / VoI | Pending; all planner probabilities remain not_assessed |
| Output | Existing single-agent cited advisory answer, not a jury verdict |
| Provenance | Planner lifecycle events, input hash, model/configuration metadata and proposal lineage; complete cryptographic audit chain pending |

Next increments should implement hybrid evidence retrieval and an explicit claims/evidence/arguments graph, then bounded specialist/refuter/moderator execution, then jury assessment and justified Bayesian/VoI computation, then final synthesis and audit verification. Reusing one local model for multiple roles must not be presented as independent expert evidence. Normative preferences and comparative utility must not be relabelled as truth probabilities.

## API

All paths below start with `/api/v1/sessions/{session_id}`. Session/run IDs are UUIDs.

| Method and path | Purpose |
| --- | --- |
| POST /planner-runs | Generate once or replay a prior run using an idempotency key |
| GET /planner-runs?limit=10&offset=0 | Paginated history; limit 1–20 |
| GET /planner-runs/{run_id} | Reload persisted status, brief, plan and execution metadata |
| GET /planner-runs/{run_id}/events | Actual lifecycle events, ordered by event ID |
| POST /planner-runs/{run_id}/adopt | Explicitly save a completed proposal as a proposed hypothesis |

Generate request:

```json
{"expected_session_revision":1,"idempotency_key":"a new UUID"}
```

Adopt request:

```json
{"expected_session_revision":1}
```

Adoption does not investigate or verify the claim. It preserves the existing three-hypothesis limit, records `author_kind: planner` and `created_by_execution_id`, and leaves status `proposed`. Repeating adoption returns the same hypothesis. Later human revisions retain their own authorship and the original proposal's history. A clarification-only run cannot be adopted.

## Execution and failure semantics

- One shared model-operation lock across baseline, saved document answers and Planner. Busy calls return 429 rather than loading concurrent models on a 4 GB GPU.
- Use **one backend process / one worker**. Multiple workers or simultaneous backend instances sharing this database are unsupported. Startup marks leftover running planner records interrupted; it never reruns inference automatically. Stop the server before invoking live pytest, which creates another application instance.
- The complete brief is sent; oversized inputs are rejected before inference rather than silently truncated. The bounded context remains 4096 and output remains 384 tokens by default. A small model may ask for clarification or fail structural validation; neither is replaced by a hard-coded successful plan.
- Maximum two model attempts, within the existing total model deadline. Invalid JSON or invalid typed content gets one repair attempt; protocol/loading/truncation failures are not disguised as successful plans.
- Once a run is started, success, model failures, cancellation and startup recovery leave durable history. Invalid requests, stale revisions, busy capacity and upfront input-budget errors can be rejected before a run starts.
- Reusing an idempotency key returns that historical record, including a failed/interrupted record, without a fresh model call. Use a new UUID for a deliberate retry. A key cannot identify a different brief revision.
- If the brief changes during inference, the stale run is stored as failed and its plan is not published. Adoption also requires the current matching brief revision.
- Terminal run rows and existing event/adoption rows reject updates/deletes through database triggers. This is local history protection, **not tamper-proof storage or a cryptographic audit chain**. The database owner can alter the database outside application protections.
- Semantic correctness, source authenticity, probabilities and evidence support are not established by schema validation. No generated confidence scores are accepted. Planner calls use the brief as untrusted data; this does not guarantee prompt-injection immunity.
- Full prompts/invalid raw outputs are not an audit archive in this increment. The saved brief, versioned prompt identifier, input hash, terminal proposal/error, observed installed-model digest, configuration and available token/timing telemetry support traceability. Registry digest is observed before the call, not cryptographically attested inference.
- Local-only API; no user authentication. Human-requested adoption is not authenticated identity. No cloud fallback, new models or dependencies are introduced.

## Install on Windows (PowerShell 7)

Download `Chanakya_Backend_Increment_6.zip` into the project root. Stop the backend with Ctrl+C first; keep Ollama available. Preserve any uncommitted UI fixes. The patch contains backend and documentation only.

```powershell
cd "C:\1_PLACEMENT\FINAL PROJECTS\chanakya"
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true

# Verify that you are using the integrated backend baseline.
git branch --show-current
$extractPath = Join-Path $env:TEMP ("chanakya-inc6-" + [guid]::NewGuid().ToString("N"))
Expand-Archive -LiteralPath ".\Chanakya_Backend_Increment_6.zip" -DestinationPath $extractPath
$patchPath = Join-Path $extractPath "increment-6.patch"
git apply --check "$patchPath"
git switch -c brains/increment-6-typed-planner
git apply "$patchPath"
cd backend
```

The expected starting branch is `integration/increment-5-local-research-ui`, including commit `a2396de`. If `git apply --check` fails, stop and inspect the message; do not force or re-extract older increments. If you already created the new branch, stay on it rather than trying to create it twice. Do not reapply a successfully applied patch.

Back up the configured SQLite database before upgrading. This reads `.env` through the application's settings and uses SQLite's backup API, including committed WAL data:

```powershell
@'
from app.core.config import Settings
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
p = Settings().database_path
if p.exists():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = p.with_name(p.stem + ".before-inc6-" + stamp + ".sqlite3")
    with sqlite3.connect(p) as source, sqlite3.connect(backup) as target:
        source.backup(target)
    print("Database backup:", backup)
else:
    print("No existing database; migration will create it.")
'@ | .\.venv\Scripts\python.exe -

.\.venv\Scripts\python.exe -m app.db.migrate
.\.venv\Scripts\python.exe -m pytest -q -m "not live"
```

Expected non-live result: **169 passed, 3 deselected**. The existing Starlette/httpx deprecation warning is separate from test failures. Migration adds revision `0004_planning`; existing sessions, documents, answers and hypothesis versions remain in place. No dependency update is needed when Increment 5 already runs.

## Real Qwen verification

With the backend stopped and Ollama open, run this from `backend`:

```powershell
$env:CHANAKYA_RUN_LIVE_TESTS = "1"
try {
    .\.venv\Scripts\python.exe -m pytest -q -m live -s
}
finally {
    Remove-Item Env:CHANAKYA_RUN_LIVE_TESTS -ErrorAction SilentlyContinue
}
```

This runs the two existing live answer checks plus the new Planner check. The new check uses a clearly synthetic session, prints the actual plan for manual relevance review, verifies replay and explicit adoption when a hypothesis is returned, and permits a legitimate clarification response. Passing structure tests does not establish that a plan is useful; inspect its wording and queries. Live tests create synthetic saved records. Never run them alongside the server for this single-process increment.

Then start the backend and leave this terminal running:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --no-access-log
```

## Inspect a real proposal through the running API

In a **second** PowerShell terminal:

```powershell
$ErrorActionPreference = "Stop"
$api = "http://127.0.0.1:8000"
$health = Invoke-RestMethod "$api/api/v1/health"
if (-not $health.storage_ready -or $health.increment -ne 6) { throw "Increment 6 is not ready." }

$brief = @{
    query = "Is full deployment approved?"
    domain_key = "education"
    objective = "Determine the approved deployment scope from written policy."
    constraints = @("Do not assume approval without evidence.")
    success_criteria = @("Identify which policy evidence must be checked.")
} | ConvertTo-Json -Depth 10
$decision = Invoke-RestMethod "$api/api/v1/sessions" -Method Post -ContentType "application/json" -Body $brief
$sessionUrl = "$api/api/v1/sessions/$($decision.session_id)"
$payload = @{
    expected_session_revision = 1
    idempotency_key = [guid]::NewGuid().ToString()
} | ConvertTo-Json
$run = Invoke-RestMethod "$sessionUrl/planner-runs" -Method Post -ContentType "application/json" -Body $payload -TimeoutSec 180
$run | ConvertTo-Json -Depth 25
$runUrl = "$sessionUrl/planner-runs/$($run.run_id)"

# Save enough information to reopen from another terminal after restarting.
$checkPath = Join-Path $env:TEMP "chanakya-planner-restart-check.json"
@{ run_url = $runUrl; run_id = $run.run_id; session_url = $sessionUrl } |
    ConvertTo-Json | Set-Content -LiteralPath $checkPath -Encoding utf8
Write-Host "Saved run: $runUrl"
```

Review `plan.hypothesis`, queries and any clarification questions. Every task must say `not_executed`. A provisional claim may be phrased positively; that is a proposition to investigate, not a finding or approval. The existing evidence workspace is still the place to upload and inspect policy documents.

Only if you want to keep this proposal, in the same terminal:

```powershell
if ($run.status -ne "completed" -or $null -eq $run.plan.hypothesis) {
    throw "No hypothesis to adopt; review clarification questions or run status."
}
$adopted = Invoke-RestMethod "$runUrl/adopt" -Method Post -ContentType "application/json" `
    -Body '{"expected_session_revision":1}'
Invoke-RestMethod "$sessionUrl/hypotheses/$($adopted.hypothesis_id)" |
    ConvertTo-Json -Depth 20
```

After restarting the backend, reopen a fresh terminal and verify the saved run:

```powershell
$checkPath = Join-Path $env:TEMP "chanakya-planner-restart-check.json"
$check = Get-Content -LiteralPath $checkPath -Raw | ConvertFrom-Json
$restored = Invoke-RestMethod $check.run_url
if ($restored.run_id -ne $check.run_id) { throw "Run ID mismatch." }
$restored | ConvertTo-Json -Depth 25
Invoke-RestMethod "$($check.run_url)/events" | ConvertTo-Json -Depth 10
```

## Validation performed before packaging

169 automated non-live tests passed. Coverage includes six typed routes, malformed/repair outputs, context limits, shared model capacity, stale briefs, replay, explicit and concurrent adoption, original/manual lineage, immutable history, model timeouts, startup interruption recovery, and migration from a populated previous schema. The OpenAPI snapshot is regenerated from the application.

These tests use controlled providers. The new real Qwen Planner test must run on the user's Windows machine; previous live answer success does not establish this new prompt's performance. No claim of completed council reasoning, semantic retrieval, calibrated confidence, or tamper-evident logging is made.

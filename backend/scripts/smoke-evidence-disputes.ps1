param([string]$ApiBase = "http://127.0.0.1:8000")
$ErrorActionPreference = "Stop"
function Send-Json {
    param([string]$Uri, [hashtable]$Payload)
    Invoke-RestMethod -Uri $Uri -Method Post -ContentType "application/json" `
        -Body ($Payload | ConvertTo-Json -Depth 15) -TimeoutSec 600
}
$health = Invoke-RestMethod "$ApiBase/api/v1/health"
if (-not $health.storage_ready) { throw "Start the migrated backend first." }
$decision = Send-Json "$ApiBase/api/v1/sessions" @{
    query = "Is full deployment approved?"
    domain_key = "education"
    constraints = @("Synthetic test only; not an actual organisation policy")
}
$sessionUrl = "$ApiBase/api/v1/sessions/$($decision.session_id)"
$hypothesis = Send-Json "$sessionUrl/hypotheses" @{
    expected_session_revision = 1
    content = @{ type = "factual"; claim = "Full deployment is approved."; scope = "Synthetic policy test." }
}
$policyPath = Join-Path $env:TEMP ("chanakya-evidence-" + [guid]::NewGuid().ToString("N") + ".txt")
try {
    Set-Content -LiteralPath $policyPath -Encoding utf8NoBOM -NoNewline `
        -Value "Only a library pilot is approved. Full deployment is not approved."
    $document = Invoke-RestMethod "$sessionUrl/documents?filename=synthetic-policy.txt&expected_session_revision=1" `
        -Method Post -ContentType "text/plain" -InFile $policyPath
}
finally { Remove-Item -LiteralPath $policyPath -ErrorAction SilentlyContinue }
$snapshot = Send-Json "$sessionUrl/evidence/retrieve" @{
    query = "full deployment approved"; expected_session_revision = 1; mode = "lexical"; limit = 1
}
$payload = @{
    expected_session_revision = 1
    snapshot_id = $snapshot.snapshot_id
    hypothesis_id = $hypothesis.hypothesis_id
    idempotency_key = [guid]::NewGuid().ToString()
    allow_one_additional_retrieval = $false
}
Write-Host "Running six real local Qwen calls. This may take several minutes."
$run = Send-Json "$sessionUrl/council-runs" $payload
if ($run.status -ne "completed" -or $run.result.turns.Count -ne 6) { throw "Council did not complete six roles." }
if ($run.result.evidence_validation.policy_version -ne "exact-quote-v1") { throw "The evidence-validation update is not active." }
$quotes = 0
foreach ($turn in $run.result.turns) {
    if ($turn.output.citations.Count -ne $turn.evidence_validation.checked_quotes.Count) { throw "Citation/quote counts differ." }
    foreach ($quote in $turn.evidence_validation.checked_quotes) {
        $passage = $run.result.evidence.PSObject.Properties[$quote.alias].Value
        if (-not $passage.excerpt.Contains($quote.quote, [StringComparison]::Ordinal)) { throw "Quotation not found in its cited passage." }
        if ($quote.semantic_support_verified) { throw "Quote membership was incorrectly labelled factual verification." }
        $quotes++
    }
}
$root = "$sessionUrl/council-runs/$($run.id)"
$disputes = Invoke-RestMethod "$root/disputes"
if (-not $disputes.assessed) { throw "Disputes were not assessed." }
$audit = Invoke-RestMethod "$root/verify"
if (-not $audit.valid) { throw "Audit verification failed." }
$replay = Send-Json "$sessionUrl/council-runs" $payload
if ($replay.id -ne $run.id) { throw "Replay returned another run." }
$checkPath = Join-Path $env:TEMP "chanakya-evidence-disputes-restart.json"
@{ run_url = $root; run_id = $run.id; audit_head = $audit.head_hash; checked_quotes = $quotes } |
    ConvertTo-Json | Set-Content -LiteralPath $checkPath -Encoding utf8
$run.result.turns | ForEach-Object {
    [pscustomobject]@{ Role = $_.role; Position = $_.output.position; Argument = $_.output.argument }
} | Format-Table -Wrap
Write-Host "Protocol checks passed. Inspect grounding manually: the policy denies full deployment."
Write-Host "Matched quotations: $quotes. Consensus: $($run.result.consensus.status). Unresolved records: $($disputes.items.Count)."
Write-Host "Saved run: $root"
Write-Host "Website: http://localhost:5174/decision/council?session=$($decision.session_id)&run=$($run.id)"
Write-Host "Restart-check record: $checkPath"

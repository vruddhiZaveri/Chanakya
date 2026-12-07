"""Collect real baseline/council outputs for human review. No model judge or invented accuracy."""

import argparse, json, time
from pathlib import Path
from uuid import uuid4
import httpx


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("Choose a new output path; existing results are preserved.")
    cases = json.loads(
        (Path(__file__).resolve().parents[1] / "benchmarks/cases.json").read_text()
    )
    records = []
    with httpx.Client(
        base_url="http://127.0.0.1:8000/api/v1", trust_env=False, timeout=540
    ) as c:
        c.get("/health").raise_for_status()

        def post(path, payload=None, **kw):
            r = (
                c.post(path, json=payload, **kw)
                if payload is not None
                else c.post(path, **kw)
            )
            r.raise_for_status()
            return r.json()

        for case in cases:
            started = time.perf_counter()
            entry = {
                "case": case,
                "status": "started",
                "human_review": {
                    "grounded": None,
                    "handles_conflict_or_gap": None,
                    "notes": "",
                },
            }
            try:
                sid = post(
                    "/sessions", {"query": case["question"], "domain_key": "general"}
                )["session_id"]
                path = "/sessions/" + sid
                post(
                    path
                    + "/documents?filename=benchmark.txt&expected_session_revision=1",
                    content=case["document"].encode(),
                    headers={"Content-Type": "text/plain"},
                )
                hyp = post(
                    path + "/hypotheses",
                    {
                        "expected_session_revision": 1,
                        "content": {
                            "type": "factual",
                            "claim": case["claim"],
                            "scope": "Synthetic benchmark only.",
                        },
                    },
                )
                snap = post(
                    path + "/evidence/retrieve",
                    {
                        "expected_session_revision": 1,
                        "query": case["question"],
                        "mode": "lexical",
                        "limit": 1,
                    },
                )
                if not snap["passages"]:
                    raise ValueError(
                        "No relevant passages; no model result was fabricated."
                    )
                t = time.perf_counter()
                entry["baseline"] = post(
                    path + "/answers",
                    {
                        "expected_session_revision": 1,
                        "snapshot_id": snap["snapshot_id"],
                        "idempotency_key": str(uuid4()),
                    },
                )
                entry["baseline_seconds"] = time.perf_counter() - t
                t = time.perf_counter()
                entry["council"] = post(
                    path + "/council-runs",
                    {
                        "expected_session_revision": 1,
                        "snapshot_id": snap["snapshot_id"],
                        "hypothesis_id": hyp["hypothesis_id"],
                        "idempotency_key": str(uuid4()),
                        "allow_one_additional_retrieval": False,
                    },
                )
                entry["council_seconds"] = time.perf_counter() - t
                entry["status"] = "collected_for_human_review"
            except Exception as error:
                entry.update(
                    status="failed",
                    error_type=type(error).__name__,
                    error=str(error)[:300],
                )
            entry["elapsed_seconds"] = time.perf_counter() - started
            records.append(entry)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(
                json.dumps(
                    {
                        "notice": "Four synthetic sanity scenarios, not a representative benchmark or proof of improved decision quality. Expected labels are author-specified. Score evidence support manually.",
                        "records": records,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            print(case["id"] + ": " + entry["status"], flush=True)


if __name__ == "__main__":
    main()

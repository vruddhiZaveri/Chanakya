"""Record model-position differences without claiming factual adjudication."""


def assess_disputes(context, turns):
    positions = {t["output"]["position"] for t in turns}
    conflict = {"supports", "contradicts"} <= positions
    uncertain = "uncertain" in positions
    status = "contested" if conflict else "unresolved" if uncertain else "agreed"
    records = []
    if conflict or uncertain:
        records.append({
            "id": "dispute:1",
            "hypothesis_version_id": context["hypothesis"]["version_id"],
            "claim": context["hypothesis"]["content"]["claim"],
            "kind": "position_conflict" if conflict else "declared_uncertainty",
            "status": "unresolved",
            "participants": [
                {"argument_id": "argument:" + str(i), "role": t["role"],
                 "position": t["output"]["position"], "citations": t["output"]["citations"]}
                for i, t in enumerate(turns, 1)
            ],
            "resolution": None,
            "reason": "Opposing model positions remain on record; a later jury or synthesis does not erase them."
                if conflict else "At least one role declared uncertainty; no verified resolution is recorded.",
            "semantic_conflict_verified": False,
        })
    return {
        "status": status,
        "positions": [{"role": t["role"], "position": t["output"]["position"]} for t in turns],
        "disputes": records,
        "policy_version": "preserve-all-positions-v1",
        "meaning": "All six recorded positions are considered. Agreement is among correlated local outputs, not independent proof or a probability. Disputes are position signals, not verified factual contradictions.",
    }

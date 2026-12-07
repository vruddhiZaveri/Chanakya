"""Deterministic quotation checks; never a semantic entailment verifier."""


class EvidenceGateError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def validate_quotes(output, sources):
    citations = output.citations
    if len(set(citations)) != len(citations) or set(citations) - sources.keys():
        raise EvidenceGateError("invalid_evidence_alias")
    if output.position != "uncertain" and not citations:
        raise EvidenceGateError("missing_evidence_reference")
    aliases = [q.alias for q in output.quotes]
    if len(set(aliases)) != len(aliases) or set(aliases) != set(citations):
        raise EvidenceGateError("quote_citation_mismatch")
    checks = []
    for q in output.quotes:
        passage = sources[q.alias]
        excerpt = passage["excerpt"]
        if len(q.text.strip()) < 8:
            raise EvidenceGateError("quote_too_short")
        # Exact Unicode and case matching. No whitespace or punctuation repairs.
        start = excerpt.find(q.text)
        if start < 0:
            raise EvidenceGateError("quote_not_in_passage")
        page_start = passage["start_char"] + start
        checks.append({
            "alias": q.alias,
            "source_id": passage["source_id"],
            "document_id": passage["document_id"],
            "document_version_id": passage["document_version_id"],
            "page": passage["page"],
            "quote": q.text,
            "excerpt_start_char": start,
            "excerpt_end_char": start + len(q.text),
            "page_start_char": page_start,
            "page_end_char": page_start + len(q.text),
            "match_selection": "first_exact_occurrence",
            "quote_membership_verified": True,
            "semantic_support_verified": False,
        })
    return {
        "policy_version": "exact-quote-v1",
        "status": "quotes_matched" if checks else "no_citations",
        "checked_quotes": checks,
        "semantic_support_verified": False,
        "source_authenticity_verified": False,
        "notice": "Exact quotation membership is checked. Relevance, entailment and source authenticity remain unverified.",
    }


def evidence_summary(turns, sources):
    # A matching file hash means duplicate bytes, not independent corroboration.
    groups = {}
    for alias, source in sources.items():
        groups.setdefault(source["document_sha256"], []).append(alias)
    return {
        "policy_version": "exact-quote-v1",
        "checked_quotes": sum(len(t["evidence_validation"]["checked_quotes"]) for t in turns),
        "arguments_without_citations": [t["role"] for t in turns if not t["output"]["citations"]],
        "same_file_evidence_groups": [aliases for aliases in groups.values() if len(aliases) > 1],
        "independent_source_count": None,
        "semantic_support_verified": False,
        "source_authenticity_verified": False,
        "notice": "Quoted text matches stored passages; this does not certify the argument. Shared file groups do not establish independence of other files.",
    }

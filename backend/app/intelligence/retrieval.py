import asyncio
import hashlib
import json
import math
from uuid import uuid4
from sqlalchemy import select, insert
from starlette.concurrency import run_in_threadpool
from app.core.errors import BackendError
from app.decisions.repository import now
from app.evidence.tables import documents, passages, retrievals
from app.evidence.schemas import EvidenceSnapshot, Passage
from app.evidence.retrieval import rank
from app.llm.ollama import OllamaProvider
from app.intelligence.tables import embedding_cache


def normalize(vector):
    if (
        not isinstance(vector, list)
        or not 2 <= len(vector) <= 4096
        or any(type(x) not in (int, float) or not math.isfinite(x) for x in vector)
    ):
        raise BackendError(
            "invalid_embedding",
            "The embedding provider returned an invalid vector.",
            502,
        )
    scale = math.sqrt(sum(x * x for x in vector))
    if not math.isfinite(scale) or scale <= 0:
        raise BackendError(
            "invalid_embedding", "The embedding has no finite direction.", 502
        )
    return [x / scale for x in vector]


class HybridRetrieval:
    def __init__(self, database, evidence, baseline):
        self.database, self.evidence, self.baseline = database, evidence, baseline

    def corpus(self, sid, payload):
        with self.database.transaction() as c:
            self.evidence._session(c, sid, payload.expected_session_revision)
            docs = list(
                c.execute(
                    select(documents)
                    .where(documents.c.session_id == sid)
                    .order_by(documents.c.id)
                ).mappings()
            )
            ids = set(payload.document_ids)
            if len(ids) != len(payload.document_ids):
                raise BackendError(
                    "duplicate_documents", "Document selection must be distinct.", 422
                )
            if ids - set(x["id"] for x in docs):
                raise BackendError(
                    "document_not_found",
                    "Selected documents must belong to this decision.",
                    404,
                )
            docs = [dict(x) for x in docs if not ids or x["id"] in ids]
            rows = [
                dict(x)
                for x in c.execute(
                    select(passages)
                    .where(passages.c.document_id.in_([x["id"] for x in docs]))
                    .order_by(passages.c.id)
                ).mappings()
            ]
            if payload.mode == "hybrid" and len(rows) > 128:
                raise BackendError(
                    "embedding_corpus_limit",
                    "Select fewer documents: one semantic search permits at most 128 passages.",
                    422,
                )
            return docs, rows

    def cache(self, key, model, digest, vector=None):
        with self.database.transaction(write=vector is not None) as c:
            prior = (
                c.execute(select(embedding_cache).where(embedding_cache.c.key == key))
                .mappings()
                .first()
            )
            if prior:
                return prior["vector"]
            if vector is not None:
                c.execute(
                    insert(embedding_cache).values(
                        key=key, model=model, digest=digest, vector=vector
                    )
                )
            return vector

    async def vector(self, provider, digest, text):
        key = hashlib.sha256(
            json.dumps(
                [provider.settings.model_name, digest, "nomic-prefix-v1", text],
                ensure_ascii=False,
            ).encode()
        ).hexdigest()
        cached = await run_in_threadpool(
            self.cache, key, provider.settings.model_name, digest
        )
        if cached is not None:
            return normalize(cached)
        data = await provider._request(
            "POST",
            "/api/embed",
            {
                "model": provider.settings.model_name,
                "input": text,
                "truncate": False,
                "keep_alive": "5m",
                "options": {"num_gpu": 0},
            },
        )
        vectors = data.get("embeddings")
        if (
            data.get("model") != provider.settings.model_name
            or not isinstance(vectors, list)
            or len(vectors) != 1
        ):
            raise BackendError(
                "invalid_embedding",
                "Unexpected embedding response shape or model.",
                502,
            )
        vector = normalize(vectors[0])
        return await run_in_threadpool(
            self.cache, key, provider.settings.model_name, digest, vector
        )

    async def search(self, sid, payload):
        if payload.mode == "lexical":
            from app.evidence.schemas import SearchRequest

            return await run_in_threadpool(
                self.evidence.search,
                sid,
                SearchRequest(**payload.model_dump(exclude={"mode"})),
            )
        if self.baseline._lock.locked():
            raise BackendError(
                "model_busy", "Another local inference operation is active.", 429, True
            )
        async with self.baseline._lock:
            try:
                async with asyncio.timeout(180):
                    docs, rows = await run_in_threadpool(self.corpus, sid, payload)
                    if not rows:
                        raise BackendError(
                            "no_evidence",
                            "Upload a document before semantic retrieval.",
                            422,
                        )
                    config = self.baseline.settings.model_copy(
                        update={
                            "model_name": self.baseline.settings.embedding_model_name,
                            "expected_model_digest": None,
                        }
                    )
                    provider = OllamaProvider(self.baseline.provider.client, config)
                    installed = await provider.installed_model()
                    digest = installed["digest"]
                    q = await self.vector(
                        provider, digest, "search_query: " + payload.query
                    )
                    semantic = []
                    for row in rows:
                        v = await self.vector(
                            provider, digest, "search_document: " + row["excerpt"]
                        )
                        if len(v) != len(q):
                            raise BackendError(
                                "embedding_dimensions",
                                "Embedding dimensions changed within a search.",
                                502,
                            )
                        semantic.append((sum(a * b for a, b in zip(q, v)), row["id"]))
                    semantic.sort(key=lambda x: (-x[0], x[1]))
                    lexical = rank(rows, payload.query, len(rows))
                    rrf = {}
                    for ranking in [
                        [x["id"] for x in lexical],
                        [x[1] for x in semantic],
                    ]:
                        for i, identity in enumerate(ranking, 1):
                            rrf[identity] = rrf.get(identity, 0) + 1 / (60 + i)
                    hits = sorted(rows, key=lambda x: (-rrf[x["id"]], x["id"]))[
                        : payload.limit
                    ]
                    result = await run_in_threadpool(
                        self.save, sid, payload, docs, hits, rrf, digest
                    )
                    return result
            except TimeoutError as error:
                raise BackendError(
                    "embedding_timeout",
                    "Semantic retrieval exceeded its 180-second budget; cached vectors are retained.",
                    504,
                    True,
                ) from error

    def save(self, sid, payload, docs, hits, scores, digest):
        by_id = {d["id"]: d for d in docs}
        result = EvidenceSnapshot(
            snapshot_id=str(uuid4()),
            session_id=sid,
            brief_revision=payload.expected_session_revision,
            query=payload.query,
            created_at=now(),
            document_version_ids=[d["version_id"] for d in docs],
            retrieval_method="hybrid-bm25-cosine-rrf-v1",
            score_meaning="Reciprocal-rank fusion relevance only; not confidence or evidential strength.",
            retrieval_details={
                "embedding_model": self.baseline.settings.embedding_model_name,
                "installed_digest_before_call": digest,
                "rrf_k": 60,
                "prefix_version": "nomic-prefix-v1",
                "embedding_device_requested": "cpu",
                "source_authenticity_verified": False,
            },
            passages=[
                Passage(
                    source_id=x["id"],
                    document_id=x["document_id"],
                    document_version_id=by_id[x["document_id"]]["version_id"],
                    filename=by_id[x["document_id"]]["filename"],
                    document_sha256=by_id[x["document_id"]]["sha256"],
                    page=x["page"],
                    start_char=x["start_char"],
                    end_char=x["end_char"],
                    excerpt=x["excerpt"],
                    score=scores[x["id"]],
                )
                for x in hits
            ],
        )
        with self.database.transaction(write=True) as c:
            self.evidence._session(c, sid, payload.expected_session_revision)
            c.execute(
                insert(retrievals).values(
                    id=result.snapshot_id,
                    session_id=sid,
                    brief_revision=result.brief_revision,
                    result=result.model_dump(),
                )
            )
        return result

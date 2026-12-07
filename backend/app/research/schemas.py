from typing import Annotated, Literal
from uuid import UUID
from pydantic import Field, model_validator, field_validator
from app.schemas import StrictModel, Text
from app.intelligence.schemas import CouncilRequest, Argument

Short = Annotated[Text, Field(max_length=180)]

class Limits(StrictModel):
    calls: int = Field(default=12, ge=1, le=20)
    tokens: int = Field(default=24000, ge=1024, le=80000)
    seconds: int = Field(default=480, ge=10, le=900)
    retrievals: int = Field(default=1, ge=0, le=2)

class InvestigationRequest(CouncilRequest):
    limits: Limits = Field(default_factory=Limits)
    support_assessment: bool = True
    independent_drafts: bool = True
    preserve_disputes: Literal[True] = True
    adaptive_stopping: bool = True
    justified_revision: bool = True
    jury_order: Literal['chronological', 'reversed'] = 'chronological'
    policy_version: Literal['evidence-adaptive-v1'] = 'evidence-adaptive-v1'

class SupportAssessment(StrictModel):
    relation: Literal['supports', 'contradicts', 'insufficient', 'irrelevant']
    quote: Annotated[str, Field(min_length=8, max_length=180)]
    rationale: Short
    scope_limitation: Short

class RevisionArgument(Argument):
    revision_reason: Annotated[str, Field(min_length=10, max_length=180)]
    changed_assumption: Annotated[str, Field(max_length=120)]

    @field_validator('revision_reason')
    @classmethod
    def substantive_reason(cls, value):
        if len(value.strip()) < 10: raise ValueError('Revision reason must be substantive')
        return value.strip()

class ReviewRequest(StrictModel):
    expected_review_revision: int = Field(ge=0)
    expected_session_revision: int = Field(ge=1)
    idempotency_key: UUID
    kind: Literal['support_correction', 'source_context', 'resolve_dispute', 'reopen_dispute', 'decision_review']
    target: Annotated[Text, Field(max_length=100)]
    rationale: Annotated[Text, Field(min_length=10, max_length=1000)]
    source_aliases: list[Annotated[Text, Field(max_length=8)]] = Field(default_factory=list, max_length=3)
    relation: Literal['supports', 'contradicts', 'insufficient', 'irrelevant'] | None = None
    dispute_kind: Literal['factual', 'scope', 'assumption', 'temporal', 'jurisdiction', 'value', 'unknown'] = 'unknown'
    corrected_assumption: Annotated[str, Field(max_length=400)] = ''
    authority: Literal['primary', 'secondary', 'unknown'] = 'unknown'
    publication_date: Annotated[str, Field(max_length=40)] = ''
    jurisdiction: Annotated[str, Field(max_length=100)] = ''
    shared_origin_alias: Annotated[str, Field(max_length=8)] = ''
    decision: Literal['acknowledge', 'request_changes', 'accept_advisory'] = 'acknowledge'

    @field_validator("idempotency_key", mode="before")
    @classmethod
    def parse_key(cls, value):
        return UUID(value) if isinstance(value, str) else value

    @model_validator(mode='after')
    def required_basis(self):
        if self.kind == 'support_correction' and (not self.relation or not self.source_aliases):
            raise ValueError('A support correction needs a relationship and evidence')
        if self.kind == 'resolve_dispute' and not (self.source_aliases or self.corrected_assumption.strip()):
            raise ValueError('A resolution needs cited evidence or a corrected assumption')
        return self

class DiscoveryRequest(StrictModel):
    query: Annotated[Text, Field(min_length=3, max_length=300)]
    consent_to_external_request: Literal[True]
    limit: int = Field(default=3, ge=1, le=5)

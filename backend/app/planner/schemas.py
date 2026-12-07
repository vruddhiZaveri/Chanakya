from typing import Annotated, Literal
from uuid import UUID
from pydantic import Field, TypeAdapter, field_validator, model_validator
from app.schemas import StrictModel, Text
from app.decisions.schemas import (
    DecisionBrief,
    HypothesisContent,
    ProbabilityUnavailable,
)

Kind = Literal[
    "factual",
    "causal",
    "comparative",
    "predictive",
    "diagnostic",
    "normative",
    "clarify",
]
Short = Annotated[Text, Field(max_length=180)]


class PlannerRequest(StrictModel):
    expected_session_revision: Annotated[int, Field(ge=1)]
    idempotency_key: UUID

    @field_validator("idempotency_key", mode="before")
    @classmethod
    def parse_key(cls, value):
        return UUID(value) if isinstance(value, str) else value


class PlannerProposal(StrictModel):
    kind: Kind
    claim: Annotated[str, Field(max_length=280)]
    scope: Annotated[str, Field(max_length=180)]
    details: dict[str, str | list[str]] = Field(max_length=6)
    queries: list[Short] = Field(max_length=3)
    questions: list[Short] = Field(max_length=3)

    @model_validator(mode="after")
    def validate_content(self):
        if self.kind == "clarify":
            if (
                self.claim
                or self.scope
                or self.details
                or self.queries
                or not self.questions
            ):
                raise ValueError(
                    "Clarification requires questions and no invented hypothesis"
                )
        else:
            if not self.queries or len(set(q.casefold() for q in self.queries)) != len(
                self.queries
            ):
                raise ValueError("A plan needs distinct retrieval queries")
            self.typed_content()
        return self

    def typed_content(self):
        if self.kind == "clarify":
            return None
        # The existing discriminated hypothesis union enforces type-specific fields.
        if {"type", "claim", "scope"} & self.details.keys():
            raise ValueError("Details cannot override hypothesis identity")
        return TypeAdapter(HypothesisContent).validate_python(
            {
                "type": self.kind,
                "claim": self.claim,
                "scope": self.scope,
                **self.details,
            },
            strict=True,
        )


class InvestigationTask(StrictModel):
    task_id: str
    assigned_role: Literal["specialist", "refuter", "moderator", "jury"]
    objective: str
    depends_on: list[str]
    execution_status: Literal["not_executed"] = "not_executed"


class TypedPlan(StrictModel):
    hypothesis: HypothesisContent | None
    retrieval_queries: list[str]
    clarification_questions: list[str]
    tasks: list[InvestigationTask]
    evidence_policy: str
    evaluation_policy: str
    probability: ProbabilityUnavailable = Field(default_factory=ProbabilityUnavailable)
    routing_version: str = "typed-routing-v1"
    semantic_correctness_verified: Literal[False] = False


class PlannerRun(StrictModel):
    run_id: str
    session_id: str
    brief_revision: int
    status: Literal["running", "completed", "failed", "interrupted"]
    brief: DecisionBrief
    plan: TypedPlan | None
    model_metadata: dict | None
    error_code: str | None
    created_at: str
    completed_at: str | None
    execution_kind: Literal["local_planner"] = "local_planner"
    notice: str = (
        "This is a proposed investigation plan, not evidence, an executed council or a final recommendation."
    )


class PlannerPage(StrictModel):
    items: list[PlannerRun]
    total: int
    limit: int
    offset: int


class AdoptionRequest(StrictModel):
    expected_session_revision: Annotated[int, Field(ge=1)]


class Adoption(StrictModel):
    planner_run_id: str
    hypothesis_id: str
    hypothesis_version_id: str
    adopted_at: str
    authority: str = (
        "Human-requested adoption of a planner proposal; identity not authenticated."
    )

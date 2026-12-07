from typing import Annotated, Literal
from uuid import UUID
from pydantic import Field, field_validator, model_validator
from app.schemas import StrictModel, Text

Short = Annotated[Text, Field(max_length=180)]
Probability = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Number = Annotated[float, Field(ge=-1000000, le=1000000, allow_inf_nan=False)]


class HybridRequest(StrictModel):
    expected_session_revision: Annotated[int, Field(ge=1)]
    query: Annotated[Text, Field(min_length=3, max_length=1000)]
    document_ids: list[str] = Field(default_factory=list, max_length=10)
    limit: Annotated[int, Field(ge=1, le=3)] = 2
    mode: Literal["lexical", "hybrid"] = "hybrid"


class BeliefModel(StrictModel):
    prior: Annotated[float, Field(gt=0, lt=1, allow_inf_nan=False)]
    assume_signal_independent_given_hypothesis: bool = False
    observed_source_id: str | None = None
    likelihood_if_true: Probability | None = None
    likelihood_if_false: Probability | None = None
    rationale: Annotated[Text, Field(min_length=20, max_length=600)]
    signal_if_true: Probability | None = None
    signal_if_false: Probability | None = None
    utility_accept_true: Number = 1
    utility_accept_false: Number = -1
    utility_reject_true: Number = -1
    utility_reject_false: Number = 1
    acquisition_cost: Annotated[float, Field(ge=0, le=1000000, allow_inf_nan=False)] = 0

    @model_validator(mode="after")
    def complete_pairs(self):
        obs = [
            self.observed_source_id,
            self.likelihood_if_true,
            self.likelihood_if_false,
        ]
        if any(x is not None for x in obs) and not all(x is not None for x in obs):
            raise ValueError("Observed evidence requires a source and both likelihoods")
        if (self.signal_if_true is None) != (self.signal_if_false is None):
            raise ValueError("Future signal requires both conditional likelihoods")
        if (
            self.observed_source_id is not None
            and self.signal_if_true is not None
            and not self.assume_signal_independent_given_hypothesis
        ):
            raise ValueError(
                "Combining observed evidence and a future signal requires an explicit conditional-independence assumption"
            )
        return self


class CouncilRequest(StrictModel):
    expected_session_revision: Annotated[int, Field(ge=1)]
    snapshot_id: UUID
    hypothesis_id: UUID
    idempotency_key: UUID
    belief_model: BeliefModel | None = None
    allow_one_additional_retrieval: bool = True

    @field_validator("snapshot_id", "hypothesis_id", "idempotency_key", mode="before")
    @classmethod
    def identifiers(cls, v):
        return UUID(v) if isinstance(v, str) else v


class EvidenceQuote(StrictModel):
    alias: Annotated[Text, Field(max_length=8)]
    text: Annotated[str, Field(min_length=8, max_length=180)]


class Argument(StrictModel):
    position: Literal["supports", "contradicts", "uncertain"]
    argument: Annotated[Text, Field(max_length=180)]
    citations: list[Annotated[Text, Field(max_length=8)]] = Field(max_length=3)
    quotes: list[EvidenceQuote] = Field(max_length=3)
    limitations: list[Short] = Field(max_length=2)
    next_query: Annotated[str, Field(max_length=120)]

from app.planner.schemas import TypedPlan, InvestigationTask

# These are transparent server policies, not invented model reasoning or scores.
POLICIES = {
    "factual": (
        "Check the proposition against direct primary evidence and explicit exceptions.",
        "Categorical evidence assessment; no automatic probability.",
    ),
    "causal": (
        "Investigate temporal order, mechanisms, confounders and alternative causes.",
        "Causal assumptions require review; correlation does not establish causation.",
    ),
    "comparative": (
        "Collect comparable evidence for each alternative under the stated criteria.",
        "Compare criteria and trade-offs; preference is not a factual probability.",
    ),
    "predictive": (
        "Look for outcome definitions, time horizons and relevant historical observations.",
        "Forecast probabilities require a justified model and calibration; not assessed yet.",
    ),
    "diagnostic": (
        "Test competing latent-state explanations against observations and base-rate evidence.",
        "Diagnostic probabilities require justified priors and likelihoods; not assessed yet.",
    ),
    "normative": (
        "Identify the stated values, affected parties, constraints and competing trade-offs.",
        "Record value judgements and disagreements; do not convert preferences into truth probabilities.",
    ),
}


def build_plan(proposal):
    hypothesis = proposal.typed_content()
    if hypothesis is None:
        return TypedPlan(
            hypothesis=None,
            retrieval_queries=[],
            clarification_questions=proposal.questions,
            tasks=[],
            evidence_policy="Ask the user for missing context before proposing a hypothesis.",
            evaluation_policy="No assessment or belief update has been performed.",
        )
    evidence, evaluation = POLICIES[hypothesis.type]
    objectives = [
        ("specialist", evidence),
        (
            "refuter",
            "Find counterevidence, missing assumptions, scope mismatches and alternative explanations.",
        ),
        (
            "moderator",
            "Organize agreements and disagreements; identify whether more evidence is required.",
        ),
        ("jury", evaluation),
    ]
    tasks = [
        InvestigationTask(
            task_id=f"T{i}",
            assigned_role=role,
            objective=objective,
            depends_on=[] if i == 1 else [f"T{i-1}"],
        )
        for i, (role, objective) in enumerate(objectives, 1)
    ]
    return TypedPlan(
        hypothesis=hypothesis,
        retrieval_queries=proposal.queries,
        clarification_questions=proposal.questions,
        tasks=tasks,
        evidence_policy=evidence,
        evaluation_policy=evaluation,
    )

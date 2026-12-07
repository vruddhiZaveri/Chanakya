"""Exact binary inference for an explicitly supplied human model; never LLM confidence."""

from app.core.errors import BackendError


def posterior(prior, yes, no):
    denominator = prior * yes + (1 - prior) * no
    if denominator <= 0:
        raise BackendError(
            "impossible_evidence",
            "Evidence has zero probability under the supplied model.",
            422,
        )
    return prior * yes / denominator


def evaluate(model, kind, source_ids):
    if model is None:
        return {
            "status": "not_assessed",
            "prior": None,
            "posterior": None,
            "voi": None,
            "reason": "No justified probability model was supplied.",
        }
    if kind not in {"factual", "predictive", "diagnostic"}:
        raise BackendError(
            "inference_type_mismatch",
            "This binary model is not valid for comparative utility, causal identification or normative values.",
            422,
        )
    p = model.prior
    if model.observed_source_id is not None:
        if model.observed_source_id not in source_ids:
            raise BackendError(
                "unknown_observation",
                "Observed evidence must identify a passage supplied to this council.",
                422,
            )
        p = posterior(p, model.likelihood_if_true, model.likelihood_if_false)

    def utility(q):
        accept = q * model.utility_accept_true + (1 - q) * model.utility_accept_false
        reject = q * model.utility_reject_true + (1 - q) * model.utility_reject_false
        return max(accept, reject), (
            "accept"
            if accept > reject
            else "reject" if reject > accept else "indifferent"
        )

    baseline, action = utility(p)
    voi = None
    if model.signal_if_true is not None:
        a, b = model.signal_if_true, model.signal_if_false
        branches = []
        expected = 0
        for label, x, y in [("positive", a, b), ("negative", 1 - a, 1 - b)]:
            mass = p * x + (1 - p) * y
            if mass > 0:
                q = posterior(p, x, y)
                eu, choice = utility(q)
                expected += mass * eu
                branches.append(
                    {
                        "signal": label,
                        "probability": mass,
                        "posterior": q,
                        "best_action": choice,
                        "expected_utility": eu,
                    }
                )
        gross = max(0.0, expected - baseline)
        voi = {
            "expected_value_of_sample_information": gross,
            "cost": model.acquisition_cost,
            "net_value": gross - model.acquisition_cost,
            "collect_information": gross > model.acquisition_cost,
            "branches": branches,
            "utility_units": "User-supplied common utility units",
        }
    return {
        "status": "conditional_on_human_model",
        "prior": model.prior,
        "posterior": p,
        "recommended_model_action": action,
        "current_expected_utility": baseline,
        "voi": voi,
        "assumptions": model.model_dump(),
        "calibrated": False,
        "notice": "Mathematically computed from unverified user-supplied assumptions; not a calibrated model confidence or a jury vote.",
    }

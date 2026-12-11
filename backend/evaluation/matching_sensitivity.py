"""Offline weight-sensitivity analysis for the seeded provider catalogue."""

import json
import math
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from unittest.mock import patch

from app.matching import engine
from app.models.intake import IntakeRecord
from app.models.provider import ProviderRecord


def normalize_weights(weights: Mapping[str, float]) -> dict[str, float]:
    if not weights:
        raise ValueError("At least one scoring weight is required")
    if any(not math.isfinite(value) or value < 0 for value in weights.values()):
        raise ValueError("Scoring weights must be finite and non-negative")
    total = sum(weights.values())
    if total <= 0:
        raise ValueError("Scoring weights must have a positive sum")
    return {key: value / total for key, value in weights.items()}


def build_weight_scenarios(
    weights: Mapping[str, float],
    *,
    relative_change: float = 0.2,
) -> dict[str, dict[str, float]]:
    if not 0 < relative_change < 1:
        raise ValueError("relative_change must be between 0 and 1")
    baseline = normalize_weights(weights)
    scenarios = {"baseline": baseline}

    for key, value in baseline.items():
        other_total = sum(weight for other, weight in baseline.items() if other != key)
        if other_total <= 0:
            raise ValueError(f"Cannot perturb the only non-zero weight: {key}")
        for label, factor in (("lower", 1 - relative_change), ("higher", 1 + relative_change)):
            adjusted = value * factor
            remaining = 1 - adjusted
            scenario = {
                other: weight * remaining / other_total
                for other, weight in baseline.items()
                if other != key
            }
            scenario[key] = adjusted
            scenarios[f"{key}_{label}"] = scenario
    return scenarios


def _ranked_matches(
    intake: IntakeRecord,
    providers: list[ProviderRecord],
    weights: Mapping[str, float],
) -> list[dict[str, Any]]:
    with patch.dict(engine.WEIGHTS, weights, clear=True):
        matches = engine.match_providers(intake, providers, limit=len(providers))
    names = {provider.id: provider.name for provider in providers}
    return [
        {
            "provider_id": match.provider_id,
            "name": names[match.provider_id],
            "rank": match.rank,
            "score": match.score,
        }
        for match in matches
    ]


def _score_tie_groups(matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[float, list[dict[str, Any]]] = {}
    for match in matches:
        grouped.setdefault(match["score"], []).append(match)
    return [
        {
            "score": score,
            "provider_ids": [match["provider_id"] for match in tied],
            "ranks": [match["rank"] for match in tied],
        }
        for score, tied in sorted(grouped.items(), reverse=True)
        if len(tied) > 1
    ]


def evaluate_weight_sensitivity(
    intake: IntakeRecord,
    providers: list[ProviderRecord],
    *,
    relative_change: float = 0.2,
    top_k: int = 3,
) -> dict[str, Any]:
    if top_k < 1:
        raise ValueError("top_k must be at least 1")
    baseline_weights = engine.WEIGHTS.copy()
    scenarios = build_weight_scenarios(
        baseline_weights,
        relative_change=relative_change,
    )
    ranked = {
        name: _ranked_matches(intake, providers, weights)
        for name, weights in scenarios.items()
    }
    baseline = ranked["baseline"]
    baseline_ids = [match["provider_id"] for match in baseline]
    baseline_top = set(baseline_ids[:top_k])
    comparisons: list[dict[str, Any]] = []

    for name, matches in ranked.items():
        if name == "baseline":
            continue
        ranks = {match["provider_id"]: match["rank"] for match in matches}
        shifts = [
            abs(index - ranks[provider_id])
            for index, provider_id in enumerate(baseline_ids, start=1)
            if provider_id in ranks
        ]
        top_ids = {match["provider_id"] for match in matches[:top_k]}
        comparisons.append(
            {
                "scenario": name,
                "top_k_overlap_count": len(baseline_top & top_ids),
                "top_k": [
                    {
                        "provider_id": match["provider_id"],
                        "name": match["name"],
                        "rank": match["rank"],
                        "score": match["score"],
                    }
                    for match in matches[:top_k]
                ],
                "mean_absolute_rank_shift": round(sum(shifts) / len(shifts), 3)
                if shifts
                else 0.0,
                "max_absolute_rank_shift": max(shifts, default=0),
            }
        )

    return {
        "interpretation": (
            "Sensitivity analysis only. Seed providers are synthetic and there is no "
            "caregiver-choice ground truth; this report does not measure match accuracy."
        ),
        "provider_count": len(providers),
        "matched_provider_count": len(baseline),
        "top_k": top_k,
        "relative_weight_change": relative_change,
        "baseline_weights": scenarios["baseline"],
        "baseline_top_k": baseline[:top_k],
        "baseline_score_tie_groups": _score_tie_groups(baseline),
        "comparisons": comparisons,
    }


def _demo_intake() -> IntakeRecord:
    return IntakeRecord.model_validate(
        {
            "care_recipient": {
                "age": 76,
                "current_location": {"city": "Pune", "state": "MH", "postal_code": "411038"},
            },
            "care_needs": {
                "requested_care_types": ["home_care", "skilled_nursing"],
                "activities_of_daily_living": {"mobility": True},
                "overnight_support_needed": True,
            },
            "timing": {"urgency": "within_7_days"},
            "location_preferences": {
                "preferred_city": "Pune",
                "preferred_state": "MH",
                "postal_code": "411038",
                "maximum_distance_km": 15,
            },
            "financial": {"monthly_budget_min": 18000, "monthly_budget_max": 35000},
            "preferences": {"language_preferences": ["Marathi"]},
        }
    )


def main() -> None:
    seed_path = Path(__file__).resolve().parents[2] / "data" / "providers.json"
    provider_data = json.loads(seed_path.read_text(encoding="utf-8"))
    providers = [ProviderRecord.model_validate(item) for item in provider_data]
    report = evaluate_weight_sensitivity(_demo_intake(), providers)
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

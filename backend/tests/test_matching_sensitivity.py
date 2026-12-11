import json
from pathlib import Path

import pytest

from app.matching.engine import WEIGHTS
from app.models.intake import IntakeRecord
from app.models.provider import ProviderRecord
from evaluation.matching_sensitivity import (
    build_weight_scenarios,
    evaluate_weight_sensitivity,
    normalize_weights,
)


def _providers() -> list[ProviderRecord]:
    seed_path = Path(__file__).resolve().parents[2] / "data" / "providers.json"
    return [
        ProviderRecord.model_validate(item)
        for item in json.loads(seed_path.read_text(encoding="utf-8"))
    ]


def _pune_intake() -> IntakeRecord:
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


def test_scenarios_perturb_each_noncommercial_weight() -> None:
    original = WEIGHTS.copy()
    scenarios = build_weight_scenarios(original)

    assert len(scenarios) == 13
    assert "referral_fit" not in original
    for weights in scenarios.values():
        assert sum(weights.values()) == pytest.approx(1.0)
    assert WEIGHTS == original


@pytest.mark.parametrize(
    "weights",
    [
        {},
        {"care_fit": -1.0, "budget_fit": 1.0},
        {"care_fit": float("inf"), "budget_fit": 1.0},
        {"care_fit": 0.0, "budget_fit": 0.0},
    ],
)
def test_normalize_weights_rejects_invalid_values(weights: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        normalize_weights(weights)


def test_sensitivity_report_uses_seed_catalogue_and_marks_limits() -> None:
    providers = _providers()
    report = evaluate_weight_sensitivity(_pune_intake(), providers)

    assert report["provider_count"] == len(providers)
    assert report["matched_provider_count"] > 0
    assert len(report["comparisons"]) == 12
    assert "does not measure match accuracy" in report["interpretation"]
    assert "baseline_score_tie_groups" in report
    assert all(0 <= item["top_k_overlap_count"] <= 3 for item in report["comparisons"])

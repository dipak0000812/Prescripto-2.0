import json
from pathlib import Path

from app.matching.engine import match_providers
from app.models.intake import IntakeRecord
from app.models.provider import ProviderRecord, ProviderReferral


def _load_providers() -> list[ProviderRecord]:
    seed_path = Path(__file__).resolve().parents[2] / "data" / "providers.json"
    return [ProviderRecord.model_validate(p) for p in json.loads(seed_path.read_text())]


def _pune_demo_intake() -> IntakeRecord:
    return IntakeRecord.model_validate(
        {
            "caller": {
                "name": "Anaya Kulkarni",
                "phone": "98765 43210",
                "relationship_to_care_recipient": "daughter",
            },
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
            "consent": {"consent_to_contact": True},
        }
    )


def test_match_providers_returns_top_three_ranked() -> None:
    results = match_providers(_pune_demo_intake(), _load_providers(), limit=3)
    assert 1 <= len(results) <= 3
    ranks = [r.rank for r in results]
    assert ranks == sorted(ranks)
    assert results[0].score >= results[-1].score


def test_match_providers_excludes_over_budget() -> None:
    intake = _pune_demo_intake()
    intake.financial.monthly_budget_max = 1000
    results = match_providers(intake, _load_providers(), limit=3)
    assert results == []


def test_match_explanations_include_strengths() -> None:
    results = match_providers(_pune_demo_intake(), _load_providers(), limit=1)
    assert results
    assert results[0].strengths


def test_referral_value_and_eligibility_do_not_change_provider_ranking() -> None:
    providers = _load_providers()[:2]
    providers[0] = providers[0].model_copy(
        update={"referral": ProviderReferral(eligible=True, estimated_bounty=900000)}
    )
    providers[1] = providers[1].model_copy(
        update={"referral": ProviderReferral(eligible=False, estimated_bounty=0)}
    )
    original = match_providers(_pune_demo_intake(), providers, limit=2)

    providers[0] = providers[0].model_copy(
        update={"referral": ProviderReferral(eligible=False, estimated_bounty=0)}
    )
    providers[1] = providers[1].model_copy(
        update={"referral": ProviderReferral(eligible=True, estimated_bounty=900000)}
    )
    changed = match_providers(_pune_demo_intake(), providers, limit=2)

    assert [match.provider_id for match in changed] == [match.provider_id for match in original]
    assert [match.score for match in changed] == [match.score for match in original]

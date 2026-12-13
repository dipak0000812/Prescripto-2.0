import math

from app.models.intake import IntakeRecord
from app.models.match import MatchResult
from app.models.provider import ProviderRecord

WEIGHTS = {
    "care_fit": 0.35 / 0.95,
    "budget_fit": 0.20 / 0.95,
    "location_fit": 0.15 / 0.95,
    "availability_fit": 0.10 / 0.95,
    "preference_fit": 0.10 / 0.95,
    "quality_fit": 0.05 / 0.95,
}


def match_providers(
    intake: IntakeRecord,
    providers: list[ProviderRecord],
    *,
    limit: int = 3,
    verification_status_by_id: dict[str, str] | None = None,
) -> list[MatchResult]:
    scored: list[MatchResult] = []
    for provider in providers:
        disqualifiers = _hard_disqualifiers(intake, provider)
        if disqualifiers:
            continue
        score, strengths, concerns = _score_provider(intake, provider)
        scored.append(
            MatchResult(
                provider_id=provider.id,
                provider_name=provider.name,
                provider_type=provider.provider_type,
                city=provider.address.city,
                state=provider.address.state,
                postal_code=provider.address.postal_code,
                monthly_min=provider.pricing.monthly_min,
                monthly_max=provider.pricing.monthly_max,
                languages=provider.languages,
                verification_status=(verification_status_by_id or {}).get(
                    provider.id,
                    "sample",
                ),
                score=round(score, 2),
                rank=0,
                strengths=strengths,
                concerns=concerns,
            )
        )

    scored.sort(
        key=lambda item: (
            item.verification_status == "verified" and item.score >= 70.0,
            item.score,
        ),
        reverse=True,
    )
    results = scored[:limit]
    for index, result in enumerate(results, start=1):
        result.rank = index
    return results


def _hard_disqualifiers(intake: IntakeRecord, provider: ProviderRecord) -> list[str]:
    reasons: list[str] = []
    if provider.availability.status == "unavailable":
        reasons.append("provider is not accepting referrals")
    budget_max = intake.financial.monthly_budget_max
    if budget_max is not None and provider.pricing.monthly_min > budget_max:
        reasons.append("minimum price above caller budget")

    requested_types = set(intake.care_needs.requested_care_types)
    if requested_types:
        provider_types = {provider.provider_type, *provider.care_levels}
        if requested_types.isdisjoint(provider_types):
            reasons.append("does not provide requested care type")

    for deal_breaker in intake.preferences.deal_breakers:
        if deal_breaker in provider.amenities or deal_breaker == provider.provider_type:
            reasons.append(f"deal breaker: {deal_breaker}")

    postal_code = intake.preferred_postal_code()
    max_distance = intake.location_preferences.maximum_distance_km
    if postal_code and max_distance is not None:
        distance = _approx_distance_km(postal_code, provider.address.postal_code)
        if distance > max(max_distance, provider.service_area_km):
            reasons.append("outside geographic radius")

    if intake.preferences.language_preferences and not set(
        intake.preferences.language_preferences
    ).intersection(provider.languages):
        reasons.append("language preference not supported")

    return reasons


def _score_provider(
    intake: IntakeRecord,
    provider: ProviderRecord,
) -> tuple[float, list[str], list[str]]:
    strengths: list[str] = []
    concerns: list[str] = []

    care_fit = _care_fit(intake, provider, strengths, concerns)
    budget_fit = _budget_fit(intake, provider, strengths, concerns)
    location_fit = _location_fit(intake, provider, strengths, concerns)
    availability_fit = 70.0 if provider.availability.status != "unavailable" else 20.0
    preference_fit = _preference_fit(intake, provider, strengths, concerns)
    quality_fit = min(provider.quality.rating / 5.0, 1.0) * 100
    total = (
        care_fit * WEIGHTS["care_fit"]
        + budget_fit * WEIGHTS["budget_fit"]
        + location_fit * WEIGHTS["location_fit"]
        + availability_fit * WEIGHTS["availability_fit"]
        + preference_fit * WEIGHTS["preference_fit"]
        + quality_fit * WEIGHTS["quality_fit"]
    )
    return total, strengths, concerns


def _care_fit(
    intake: IntakeRecord,
    provider: ProviderRecord,
    strengths: list[str],
    concerns: list[str],
) -> float:
    score = 50.0
    requested = set(intake.care_needs.requested_care_types)
    provider_levels = {provider.provider_type, *provider.care_levels}
    if requested and not requested.isdisjoint(provider_levels):
        score += 25
        strengths.append(f"Provides {', '.join(sorted(requested & provider_levels))}")

    if intake.care_needs.memory_concerns and provider.supports.memory_support:
        score += 10
        strengths.append("Offers memory support")
    elif intake.care_needs.memory_concerns:
        concerns.append("Memory support not clearly listed")

    if intake.care_needs.overnight_support_needed and provider.supports.overnight_supervision:
        score += 10
        strengths.append("Offers overnight supervision")

    return min(score, 100.0)


def _budget_fit(
    intake: IntakeRecord,
    provider: ProviderRecord,
    strengths: list[str],
    concerns: list[str],
) -> float:
    budget_min = intake.financial.monthly_budget_min
    budget_max = intake.financial.monthly_budget_max
    if budget_max is None:
        return 60.0

    if provider.pricing.monthly_min <= budget_max and provider.pricing.monthly_max >= (
        budget_min or 0
    ):
        strengths.append("Estimated price overlaps stated monthly budget")
        return 100.0

    if provider.pricing.monthly_min <= budget_max:
        concerns.append("Upper price range may exceed budget")
        return 70.0

    concerns.append("Pricing may exceed stated budget")
    return 20.0


def _location_fit(
    intake: IntakeRecord,
    provider: ProviderRecord,
    strengths: list[str],
    concerns: list[str],
) -> float:
    postal_code = intake.preferred_postal_code()
    if not postal_code:
        return 60.0

    distance = _approx_distance_km(postal_code, provider.address.postal_code)
    if distance <= 5:
        strengths.append(f"Located about {distance:.1f} km from your PIN code")
        return 100.0
    if distance <= 10:
        strengths.append(f"Located about {distance:.1f} km from your PIN code")
        return 85.0
    if distance <= 15:
        return 65.0

    concerns.append("May be farther than preferred distance")
    return 35.0


def _preference_fit(
    intake: IntakeRecord,
    provider: ProviderRecord,
    strengths: list[str],
    concerns: list[str],
) -> float:
    score = 60.0
    if intake.preferences.private_room_required and "private_rooms" in provider.amenities:
        score += 15
        strengths.append("Offers private rooms")
    elif intake.preferences.private_room_required:
        concerns.append("Private room availability not verified")

    if intake.preferences.pet_friendly and "pet_friendly" in provider.amenities:
        score += 10
        strengths.append("Pet friendly")

    if intake.preferences.language_preferences:
        overlap = set(intake.preferences.language_preferences).intersection(provider.languages)
        if overlap:
            score += 10
            strengths.append(f"Supports {', '.join(sorted(overlap))}-speaking families")

    if "transportation" in intake.preferences.amenities and "transportation" in provider.amenities:
        score += 5
        strengths.append("Transportation available")

    return min(score, 100.0)


# First three digits of an Indian PIN code identify a sorting district. Approximate
# centroids (lat, lon) for the demo-covered cities give realistic km distances.
_PIN_PREFIX_CENTROIDS: dict[str, tuple[float, float]] = {
    "422": (19.998, 73.789),  # Nashik
    "425": (21.350, 74.880),  # Shirpur / Dhule belt
    "411": (18.520, 73.857),  # Pune
    "400": (19.076, 72.878),  # Mumbai
    "401": (19.218, 72.978),  # Thane / Vasai belt
    "440": (21.146, 79.088),  # Nagpur
    "110": (28.614, 77.209),  # New Delhi
    "122": (28.459, 77.027),  # Gurugram
    "201": (28.535, 77.391),  # Noida
    "560": (12.972, 77.594),  # Bengaluru
    "500": (17.385, 78.487),  # Hyderabad
    "600": (13.083, 80.270),  # Chennai
    "700": (22.573, 88.364),  # Kolkata
    "380": (23.023, 72.572),  # Ahmedabad
    "302": (26.912, 75.787),  # Jaipur
}


def _haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    d_lat, d_lon = lat2 - lat1, lon2 - lon1
    h = math.sin(d_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(d_lon / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def _approx_distance_km(postal_a: str, postal_b: str) -> float:
    if postal_a[:3] == postal_b[:3]:
        return 3.0
    a = _PIN_PREFIX_CENTROIDS.get(postal_a[:3])
    b = _PIN_PREFIX_CENTROIDS.get(postal_b[:3])
    if a and b:
        return max(_haversine_km(a, b), 3.0)
    if postal_a[:2] == postal_b[:2]:
        return 40.0
    return 300.0 + abs(_pin_prefix_value(postal_a) - _pin_prefix_value(postal_b))


def _pin_prefix_value(postal_code: str) -> int:
    digits = "".join(ch for ch in postal_code if ch.isdigit())
    return int(digits[:3]) if len(digits) >= 3 else 0

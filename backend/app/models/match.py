from pydantic import BaseModel, Field


class MatchResult(BaseModel):
    provider_id: str
    provider_name: str
    provider_type: str
    city: str
    state: str
    postal_code: str
    contact_email: str | None = None
    monthly_min: int
    monthly_max: int
    languages: list[str] = Field(default_factory=list)
    verification_status: str = "sample"
    score: float
    rank: int
    strengths: list[str] = Field(default_factory=list)
    concerns: list[str] = Field(default_factory=list)
    disqualifiers: list[str] = Field(default_factory=list)

"""Typed outputs of the Scout, Auditor and Closer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field

from ..discovery.metrics import ChannelMetrics
from ..discovery.source import ChannelData, VideoData
from ..youtube.contacts import Contacts


def _score(value: Any) -> int:
    return max(0, min(100, round(float(value))))


Score = Annotated[int, BeforeValidator(_score), Field(ge=0, le=100)]


class ScoutReport(BaseModel):
    niche_score: Score = Field(description="How well the content matches the niche")
    language_score: Score = Field(description="Fit between the spoken language and the target languages")
    region_score: Score = Field(description="Fit between the audience region and the target regions")
    thumbnail_polish: int | None = Field(None, description="1 to 10, only when thumbnails are attached")
    strengths: list[str] = Field(default_factory=list, description="Up to 3 concrete strengths")
    summary: str = Field(description="One sentence")


class AuditorReport(BaseModel):
    risk_score: Score = Field(description="0 is no reason to reject, 100 is certain rejection")
    recommend_reject: bool
    objections: list[str] = Field(default_factory=list, description="Specific, evidence-based objections")
    similar_to_rejected: str = Field("", description="Name of a previously rejected creator this one resembles")
    summary: str = Field(description="One sentence")


class CloserReport(BaseModel):
    ai_score: Score = Field(description="Final score")
    promo_score: Score = Field(description="Likelihood that a paid promotion performs")
    recommended_format: Literal["shorts", "dedicated", "integration"]
    pitch_hook: str = Field(description="One or two sentences that open the pitch email")
    reasoning: str = Field(description="Two sentences weighing Scout against Auditor")


class Adjustment(BaseModel):
    """Points a rule took off after the committee had decided."""

    rule: str
    points: int


class Committee(BaseModel):
    scout: ScoutReport
    auditor: AuditorReport
    closer: CloserReport
    adjustments: list[Adjustment] = Field(default_factory=list)
    mode: Literal["llm", "heuristic"] = "heuristic"
    model: str = ""
    latency_ms: int = 0


@dataclass
class Candidate:
    """Everything known about a channel when the committee meets."""

    channel: ChannelData
    videos: list[VideoData]
    metrics: ChannelMetrics
    contacts: Contacts
    speech: dict[str, Any] = field(default_factory=dict)
    integrity: dict[str, Any] = field(default_factory=dict)
    competitor: str = ""
    comments: list[str] = field(default_factory=list)

    @property
    def language(self) -> str:
        if self.speech.get("language"):
            return self.speech["language"]
        counted = [v.language for v in self.videos if v.language]
        return max(set(counted), key=counted.count) if counted else self.channel.language

    @property
    def text(self) -> str:
        titles = " ".join(v.title for v in self.videos)
        return f"{self.channel.title} {self.channel.description} {titles}".lower()

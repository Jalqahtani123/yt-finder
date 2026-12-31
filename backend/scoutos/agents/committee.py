"""Scout → Auditor → Closer."""

from __future__ import annotations

import logging

from ..db.models import Workspace
from ..learning.fewshot import Example
from ..llm.base import LLMError, LLMProvider, LLMRequest, complete_json
from . import prompts
from .heuristics import heuristic_committee
from .schemas import AuditorReport, Candidate, CloserReport, Committee, ScoutReport

log = logging.getLogger(__name__)


def run_committee(
    provider: LLMProvider | None,
    candidate: Candidate,
    workspace: Workspace,
    examples: dict[str, list[Example]] | None = None,
    guidance: list[str] | None = None,
    thumbnails: list[bytes] | None = None,
) -> tuple[Committee, str]:
    """Returns the committee and, if AI scoring failed, why rules were used instead."""
    if provider is None:
        return heuristic_committee(candidate, workspace), ""
    brief = prompts.brief(workspace, guidance or [])
    history = prompts.past_decisions(examples or {})
    base = f"{brief}\n\n{history}\n\n{prompts.channel_data(candidate)}"
    ask = "Assess this channel."
    if thumbnails:
        ask += " The attached images are its recent thumbnails: rate their polish from 1 to 10."
    try:
        scout, first = complete_json(
            provider, LLMRequest(prompts.SCOUT, f"{base}\n\n{ask}", images=thumbnails or []), ScoutReport
        )
        auditor, second = complete_json(
            provider, LLMRequest(prompts.AUDITOR, f"{base}\n\nAudit this channel."), AuditorReport
        )
        closer, third = complete_json(
            provider, LLMRequest(prompts.CLOSER, prompts.closer_prompt(base, scout, auditor)), CloserReport
        )
    except LLMError as exc:
        log.warning("AI scoring failed, using rules: %s", exc)
        return heuristic_committee(candidate, workspace), str(exc)
    if not thumbnails:
        scout.thumbnail_polish = None
    return (
        Committee(
            scout=scout,
            auditor=auditor,
            closer=closer,
            mode="llm",
            model=third.model,
            latency_ms=first.latency_ms + second.latency_ms + third.latency_ms,
        ),
        "",
    )

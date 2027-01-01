"""The one-page brief a creator works from, as data, Markdown and PDF."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from pydantic import BaseModel, Field

from ..agents.prompts import UNTRUSTED, _clean
from ..context import AppContext
from ..core.clock import iso
from ..core.events import emit
from ..db.models import Creator, PromoCampaign, Workspace
from ..llm.base import LLMError, LLMRequest, complete_json
from ..outreach.negotiation import money
from ..outreach.windows import zone_name

log = logging.getLogger(__name__)
FORMATS = {"shorts": "Short", "dedicated": "Dedicated video", "integration": "Integration in a regular video"}
DISCLOSURE = "Turn on \u201cIncludes paid promotion\u201d and say out loud that the video is sponsored."

SYSTEM = f"""You write opening hooks for sponsored videos.
Write three different first lines the creator could say in the first five seconds. Each is under 25 words, sounds like
speech, and makes no claim about the product that is not in the brief.
{UNTRUSTED}"""


class Hooks(BaseModel):
    hooks: list[str] = Field(min_length=3, max_length=3)


def default_hooks(workspace: Workspace, creator: Creator) -> list[str]:
    product = workspace.product_name or workspace.name
    title = next((v.title for v in creator.videos if v.title), "")
    return [
        f"I gave {product} one hour. Here is what happened.",
        f"If you liked \u201c{title}\u201d, watch what I found this week."
        if title
        else f"Nobody told me {product} was like this.",
        f"Three things surprised me about {product}. The last one is why I'm still using it.",
    ]


def write_hooks(ctx: AppContext, workspace: Workspace, promo_id: int) -> list[str]:
    with ctx.db.session() as s:
        creator = s.get_one(PromoCampaign, promo_id).creator
        hooks = default_hooks(workspace, creator)
        titles = "\n".join(f"- {v.title}" for v in creator.videos[:8])
        name = creator.title
    if provider := ctx.llm(workspace):
        prompt = (
            f"Product: {workspace.product_name}. {workspace.product_pitch}\n\n"
            f"<channel_data>\n{_clean(f'{name}{chr(10)}{titles}', 2000)}\n</channel_data>"
        )
        try:
            reply, _ = complete_json(provider, LLMRequest(SYSTEM, prompt), Hooks)
            hooks = [h.strip()[:240] for h in reply.hooks]
        except LLMError as exc:
            log.warning("Hook writing fell back to defaults: %s", exc)
    with ctx.db.session() as s:
        promo = s.get_one(PromoCampaign, promo_id)
        promo.brief = {**promo.brief, "hooks": hooks}
        emit(s, workspace.id, "promos", {"promo_id": promo_id})
    return hooks


def brief(workspace: Workspace, promo: PromoCampaign) -> dict[str, Any]:
    """Built when read, so a new drop time or link is always current. Safe to show to the creator."""
    creator, zone = promo.creator, zone_name(promo.creator.country)
    product = workspace.product_name or workspace.name
    link = promo.tracking_url or workspace.product_url
    snippet = f"{product}: {link}" if link else product
    if promo.tracking_code:
        snippet += f"\nUse code {promo.tracking_code}"
    return {
        "creator": creator.title,
        "product": product,
        "pitch": workspace.product_pitch,
        "product_url": workspace.product_url,
        "format": promo.format,
        "format_label": FORMATS.get(promo.format, promo.format),
        "price": promo.price,
        "currency": promo.currency,
        "tracking_code": promo.tracking_code,
        "tracking_url": promo.tracking_url,
        "description_snippet": snippet,
        "drop_at": iso(promo.drop_at),
        "timezone": zone,
        "hooks": promo.brief.get("hooks") or default_hooks(workspace, creator),
        "notes": promo.brief.get("notes", ""),
        "disclosure": DISCLOSURE,
        "sender": workspace.sender_name,
    }


def _times(b: dict[str, Any], promo: PromoCampaign) -> str:
    if not promo.drop_at:
        return "To be agreed"
    text = f"{promo.drop_at:%A %d %B %Y, %H:%M} UTC"
    if b["timezone"] != "UTC":
        text += f" ({promo.drop_at.astimezone(ZoneInfo(b['timezone'])):%A %H:%M} in {b['timezone']})"
    return text


def _sections(workspace: Workspace, promo: PromoCampaign) -> tuple[str, list[tuple[str, str | list[str]]]]:
    b = brief(workspace, promo)
    facts = [f"Format: {b['format_label']}", f"Goes live: {_times(b, promo)}"]
    if b["price"]:
        facts.append(f"Agreed fee: {money(b['price'], b['currency'])}")
    facts.append(f"Your code: {b['tracking_code']}")
    sections: list[tuple[str, str | list[str]]] = [
        (f"About {b['product']}", b["pitch"] or b["product_url"] or b["product"]),
        ("At a glance", facts),
        ("Put this in the first lines of the description", b["description_snippet"]),
        ("Three ways to open", b["hooks"]),
    ]
    if b["notes"]:
        sections.append(("Notes", b["notes"]))
    sections.append(("Before you publish", [b["disclosure"], "Keep the link in the description for at least 30 days."]))
    return f"{b['product']} x {b['creator']}", sections


def to_markdown(workspace: Workspace, promo: PromoCampaign) -> str:
    title, sections = _sections(workspace, promo)
    out = [f"# {title}"]
    for heading, content in sections:
        if heading.startswith("Put this"):
            text = f"```\n{content}\n```"
        else:
            text = content if isinstance(content, str) else "\n".join(f"- {line}" for line in content)
        out.append(f"## {heading}\n\n{text}")
    return "\n\n".join(out) + "\n"


_FONTS = (
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/truetype/freefont/FreeSans.ttf", "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"),
    (
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ),
)
_FONTS += ((r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf"),)
_ASCII = str.maketrans({"\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'", "\u2013": "-", "\u2026": "..."})


def to_pdf(workspace: Workspace, promo: PromoCampaign) -> bytes:
    title, sections = _sections(workspace, promo)
    pdf = FPDF(format="A4")
    pdf.set_margins(22, 22, 22)
    pdf.set_auto_page_break(True, 20)
    pdf.set_title(title)
    fonts = next((pair for pair in _FONTS if all(Path(p).is_file() for p in pair)), None)
    if fonts:
        pdf.add_font("Body", "", fonts[0])
        pdf.add_font("Body", "B", fonts[1])
        logging.getLogger("fontTools").setLevel(logging.ERROR)
    family = "Body" if fonts else "Helvetica"

    def text(value: str, size: float, style: str = "", color: int = 30, gap: float = 0, indent: float = 0) -> None:
        if not fonts:  # the built-in fonts cover Latin-1 only
            value = value.translate(_ASCII).encode("latin-1", "replace").decode("latin-1")
        pdf.set_font(family, style, size)
        pdf.set_text_color(color)
        pdf.set_x(pdf.l_margin + indent)
        pdf.multi_cell(0, size * 0.52, value, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(gap)

    pdf.add_page()
    text(title, 20, "B", gap=6)
    for heading, content in sections:
        text(heading, 11.5, "B", gap=1.2)
        for line in [content] if isinstance(content, str) else content:
            text(line, 10.5, color=70, gap=0.8)
        pdf.ln(4)
    return bytes(pdf.output())

"""Render the PWA icons from the ScoutOS mark. Run after changing the logo."""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "frontend" / "public" / "icons"
INK, PAPER, BLUE = "#14181a", "#f6f7f7", "#257de0"
SVG = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
<rect width="24" height="24" rx="6" fill="{INK}"/>
<path d="M6 18A12 12 0 0 1 18 6M10.5 18A7.5 7.5 0 0 1 18 10.5" stroke="{PAPER}" stroke-width="1.8" stroke-linecap="round"/>
<circle cx="16.6" cy="16.6" r="2" fill="{BLUE}"/></svg>
"""


def render(size: int, inset: float = 0.0, rounded: bool = True) -> Image.Image:
    scale = 4
    px = size * scale
    image = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, px - 1, px - 1), radius=px * 0.25 if rounded else 0, fill=INK)
    unit = px * (1 - 2 * inset) / 24
    at = lambda v: px * inset + v * unit  # noqa: E731
    width = 1.8 * unit
    for radius in (12, 7.5):
        r = radius * unit + width / 2
        draw.arc((at(18) - r, at(18) - r, at(18) + r, at(18) + r), 180, 270, fill=PAPER, width=round(width))
        for x, y in ((18 - radius, 18), (18, 18 - radius)):
            cap = width / 2
            draw.ellipse((at(x) - cap, at(y) - cap, at(x) + cap, at(y) + cap), fill=PAPER)
    dot = 2 * unit
    draw.ellipse((at(16.6) - dot, at(16.6) - dot, at(16.6) + dot, at(16.6) + dot), fill=BLUE)
    return image.resize((size, size), Image.Resampling.LANCZOS)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "icon.svg").write_text(SVG)
    render(192).save(OUT / "icon-192.png")
    render(512).save(OUT / "icon-512.png")
    render(512, inset=0.14, rounded=False).save(OUT / "icon-maskable-512.png")

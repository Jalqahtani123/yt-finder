#!/usr/bin/env python3
"""Checks the colours of every theme against WCAG 2.2 AA, straight from the stylesheet the app uses.

Text needs 4.5:1, borders, focus rings and chart colours 3:1. Also refuses colours written outside the theme tokens.
Run it after changing frontend/src/styles/tokens.css. Exits with 1 when something fails.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / "frontend" / "src"
TOKENS = SOURCE / "styles" / "tokens.css"
DESKTOP = SOURCE.parent.parent / "desktop"
THEMES = ("graphite", "paper", "forest", "midnight-ink")
GROUNDS = ("bg-sunken", "bg-canvas", "bg-surface", "bg-elevated")
TEXT = ("ink-primary", "ink-secondary", "ink-muted", "accent", "positive", "warning", "danger", "info")
TONES = ("accent", "positive", "warning", "danger", "info")
# A tint is darker than the surface, so muted text on it falls short in two themes.
BANNED_ON_TINT = re.compile(r"bg-(?:accent|positive|warning|danger|info)-soft\b[^\"'`]*\btext-ink-muted\b|\btext-ink-muted\b[^\"'`]*bg-(?:accent|positive|warning|danger|info)-soft\b")
PALETTE = re.compile(
    r"\b(?:bg|text|border|fill|stroke|ring|from|to|via)-(?:slate|gr[ae]y|zinc|neutral|stone|red|orange|amber|yellow|lime"
    r"|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-\d"
)

Rgb = tuple[int, int, int]


def rgb(value: str) -> Rgb:
    return int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16)


def luminance(colour: Rgb) -> float:
    red, green, blue = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (c / 255 for c in colour))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(a: Rgb, b: Rgb) -> float:
    light, dark = sorted((luminance(a), luminance(b)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def mix(tone: Rgb, ground: Rgb, share: float) -> Rgb:
    """What color-mix(in srgb, tone share%, ground) paints."""
    red, green, blue = (round(t * share + g * (1 - share)) for t, g in zip(tone, ground, strict=True))
    return red, green, blue


def block(css: str, selector: str) -> dict[str, str]:
    found = re.search(re.escape(selector) + r"\s*\{([^{}]*--bg-sunken[^{}]*)\}", css)
    if not found:
        raise SystemExit(f"{TOKENS.name} has no colours for {selector}")
    return dict(re.findall(r"--([\w-]+):\s*([^;]+);", found[1]))


def pairs(tokens: dict[str, str]) -> list[tuple[str, float, float]]:
    """(name, contrast, needed) for everything a theme puts next to each other."""
    colour = {name: rgb(value) for name, value in tokens.items() if re.fullmatch(r"#[0-9A-Fa-f]{6}", value)}
    surface, share = colour["bg-surface"], float(tokens["tint-alpha"].rstrip("%")) / 100
    found = [(f"{ink} on {ground}", contrast(colour[ink], colour[ground]), 4.5) for ink in TEXT for ground in GROUNDS]
    found += [(f"{edge} on {ground}", contrast(colour[edge], colour[ground]), 3.0)
              for edge in ("border-strong", "focus-ring") for ground in GROUNDS]  # fmt: skip
    found += [(f"accent-ink on {fill}", contrast(colour["accent-ink"], colour[fill]), 4.5)
              for fill in ("accent", "accent-hover")]  # fmt: skip
    # The filled part of a bar next to its empty part, such as for the download of an update.
    found += [(f"{tone} bar on bg-sunken", contrast(colour[tone], colour["bg-sunken"]), 3.0) for tone in TONES]
    found.append(("bg-canvas on positive", contrast(colour["bg-canvas"], colour["positive"]), 4.5))
    for tone in TONES:
        tint = mix(colour[tone], surface, share)
        found += [(f"{ink} on {tone} tint", contrast(colour[ink], tint), 4.5)
                  for ink in (tone, "ink-primary", "ink-secondary")]  # fmt: skip
    found += [(f"series-{n} on bg-surface", contrast(colour[f"series-{n}"], surface), 3.0) for n in (1, 2, 3)]
    return found


def stray_colours() -> list[str]:
    problems = []
    for path in sorted(SOURCE.rglob("*.tsx")):
        for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
            where = f"{path.relative_to(SOURCE)}:{number}"
            if PALETTE.search(line):
                problems.append(f"{where}: a fixed palette colour. Use a theme token")
            if any(hexed.lower() != "#000" for hexed in re.findall(r"#[0-9a-fA-F]{3,8}\b(?!;)", line)):  # #000 is a mask
                problems.append(f"{where}: a fixed hex colour. Use a theme token")
            if BANNED_ON_TINT.search(line):
                problems.append(f"{where}: muted text on a tint. Use text-ink-secondary")
    return problems


def desktop_colours(css: str) -> list[str]:
    """The desktop window and its start page are painted before the app's stylesheet is there, in colours of their own."""
    splash = (DESKTOP / "splash" / "splash.css").read_text("utf-8")
    window = (DESKTOP / "src-tauri" / "src" / "theme.rs").read_text("utf-8")
    wanted = {theme: block(css, f'[data-theme="{theme}"]') for theme in THEMES}
    problems = []
    rules = [(f'[data-theme="{theme}"]', theme) for theme in THEMES] + [(":root:not([data-theme])", "paper")]
    for selector, theme in rules:
        found = re.search(re.escape(selector) + r"\s*\{([^{}]*--bg-canvas[^{}]*)\}", splash)
        for name, value in re.findall(r"--([\w-]+):\s*([^;]+);", found[1]) if found else [("bg-canvas", "nothing")]:
            if value.lower() != wanted[theme][name].lower():
                problems.append(f"splash.css: {name} of {selector} is {value}, the app has {wanted[theme][name]}")
    for theme in THEMES:
        found = re.search(rf'"{theme}", canvas: Color\(0x(\w\w), 0x(\w\w), 0x(\w\w)', window)
        if not found or f"#{''.join(found.groups())}".lower() != wanted[theme]["bg-canvas"].lower():
            problems.append(f"theme.rs: the window is not painted like the {theme} theme")
    return problems


def icon_pairs() -> list[tuple[str, float, float]]:
    """The icon in the tray lies on a dark or a light bar and has to be seen on both."""
    icon = (SOURCE.parent / "public" / "icons" / "icon.svg").read_text("utf-8")
    tile, waves, dot = (rgb(value) for value in re.findall(r'(?:fill|stroke)="(#[0-9a-fA-F]{6})"', icon))
    dark, light = rgb("#202020"), rgb("#F3F3F3")
    return [
        ("icon waves on its tile", contrast(waves, tile), 3.0),
        ("icon dot on its tile", contrast(dot, tile), 3.0),
        ("icon tile on a light bar", contrast(tile, light), 3.0),
        ("icon waves on a dark bar", contrast(waves, dark), 3.0),
    ]


def main() -> int:
    css = TOKENS.read_text("utf-8")
    failed = checked = 0
    for theme in THEMES:
        tokens = block(css, f'[data-theme="{theme}"]')
        rows = pairs(tokens)
        checked += len(rows)
        bad = [row for row in rows if row[1] < row[2]]
        failed += len(bad)
        for name, ratio, needed in bad:
            print(f"FAIL  {theme}: {name} is {ratio:.2f}:1, needs {needed}:1")
        name, ratio, needed = min(rows, key=lambda row: row[1] / row[2])
        print(f"{theme}: {len(rows) - len(bad)} of {len(rows)} pairs pass. Closest: {name}, {ratio:.2f}:1 of {needed}:1")
    for name, ratio, needed in icon_pairs():
        checked += 1
        if ratio < needed:
            failed += 1
            print(f"FAIL  {name} is {ratio:.2f}:1, needs {needed}:1")
    problems = stray_colours() + desktop_colours(css)
    if block(css, ":root:not([data-theme])") != block(css, '[data-theme="paper"]'):
        problems.append("tokens.css: the fallback for pages without scripts differs from the paper theme")
    for problem in problems:
        print(f"FAIL  {problem}")
    print(f"{checked} pairs checked, {failed} failed")
    return 1 if failed or problems else 0


if __name__ == "__main__":
    sys.exit(main())

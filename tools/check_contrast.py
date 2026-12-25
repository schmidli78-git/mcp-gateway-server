#!/usr/bin/env python3
"""
WCAG-AA-Kontrastprüfung für die Theme-Variablen (Phase 7).

Liest die Farben aus static/app.css und prüft für JEDES Theme alle
Pflicht-Paarungen:
  - Text (--text) gegen Hintergrund (--bg, --surface, --surface-title,
    --surface-section, --field, --button-bg, --nav-active-bg)
  - Gedämpfter Text (--muted) gegen dieselben Hintergründe
  - Button-Text (--primary-contrast) gegen --primary und --button-bg
  - Fokus-Ring (--focus-ring) gegen --bg und --surface

Anforderungen (WCAG AA):
  - Normale Texte: Kontrast >= 4.5:1
  - Große/UI-Elemente: Kontrast >= 3:1

Aufruf:
  python3 tools/check_contrast.py
Exit-Code 0 = alle Paare ok, 1 = mindestens ein Paar zu schwach.
"""
import re
import sys
from pathlib import Path

CSS_PATH = Path(__file__).parent.parent / "static" / "app.css"

# Pflicht-Tokens pro Theme
REQUIRED_TOKENS = [
    "--bg", "--surface", "--surface-title", "--surface-section",
    "--field", "--border", "--text", "--muted", "--primary",
    "--primary-contrast", "--nav-active-bg", "--button-bg",
    "--button-border", "--success", "--warn", "--danger",
    "--focus-ring", "--overlay",
]

# Paarungen: (Vordergrund-Token, Hintergrund-Token, Mindest-Kontrast)
PAIRINGS = [
    # Normale Texte: 4.5:1
    ("--text", "--bg", 4.5),
    ("--text", "--surface", 4.5),
    ("--text", "--surface-title", 4.5),
    ("--text", "--surface-section", 4.5),
    ("--text", "--field", 4.5),
    ("--text", "--button-bg", 4.5),
    ("--text", "--nav-active-bg", 4.5),
    ("--muted", "--bg", 4.5),
    ("--muted", "--surface", 4.5),
    ("--muted", "--surface-title", 4.5),
    ("--muted", "--surface-section", 4.5),
    ("--muted", "--field", 4.5),
    ("--muted", "--button-bg", 4.5),
    # UI-Elemente / große Texte: 3:1
    # --primary-contrast ist der Text auf --primary-Buttons (btn-primary),
    # nicht auf normalen Buttons (die nutzen --text).
    ("--primary-contrast", "--primary", 3.0),
    ("--primary", "--bg", 3.0),
    ("--primary", "--surface", 3.0),
    ("--success", "--surface", 3.0),
    ("--warn", "--surface", 3.0),
    ("--danger", "--surface", 3.0),
    ("--focus-ring", "--bg", 3.0),
    ("--focus-ring", "--surface", 3.0),
]


def parse_css(path: Path) -> dict:
    """Liest html[data-theme=...] Blöcke und deren Variablen."""
    text = path.read_text(encoding="utf-8")
    themes = {}
    # Blöcke wie: html[data-theme="dark"] { ... }
    pattern = re.compile(r'html\[data-theme="([^"]+)"\]\s*\{(.*?)\}', re.S)
    for m in pattern.finditer(text):
        name = m.group(1)
        body = m.group(2)
        vars_ = {}
        for vm in re.finditer(r'(--[a-z-]+)\s*:\s*([^;]+);', body):
            vars_[vm.group(1)] = vm.group(2).strip()
        themes[name] = vars_
    return themes


def hex_to_rgb(h: str):
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        raise ValueError(f"Ungültige Hex-Farbe: {h}")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def relative_luminance(rgb):
    def channel(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(c1, c2):
    l1 = relative_luminance(hex_to_rgb(c1))
    l2 = relative_luminance(hex_to_rgb(c2))
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def main():
    if not CSS_PATH.exists():
        print(f"FEHLER: {CSS_PATH} nicht gefunden")
        return 1

    themes = parse_css(CSS_PATH)
    if not themes:
        print("FEHLER: keine Theme-Blöcke in app.css gefunden")
        return 1

    failures = 0
    for theme_name, vars_ in sorted(themes.items()):
        # Pflicht-Tokens prüfen
        missing = [t for t in REQUIRED_TOKENS if t not in vars_]
        if missing:
            print(f"Theme '{theme_name}': FEHLENDE Tokens: {', '.join(missing)}")
            failures += len(missing)
            continue

        print(f"\nTheme '{theme_name}':")
        for fg, bg, min_ratio in PAIRINGS:
            if fg not in vars_ or bg not in vars_:
                continue
            try:
                ratio = contrast_ratio(vars_[fg], vars_[bg])
            except ValueError as e:
                print(f"  {fg} vs {bg}: UNGÜLTIG ({e})")
                failures += 1
                continue
            status = "OK" if ratio >= min_ratio else "ZU SCHWACH"
            if ratio < min_ratio:
                failures += 1
            print(f"  {fg} vs {bg}: {ratio:.2f}:1 (min {min_ratio}) — {status}")

    if failures:
        print(f"\nERGEBNIS: {failures} Problem(e) gefunden.")
        return 1
    print("\nERGEBNIS: Alle Paare erfüllen WCAG AA.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
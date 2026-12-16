"""Fetch SIL OFL 1.1 Noto Sans + Noto Sans Devanagari fonts for Linux/Render PDF export."""

from pathlib import Path
import sys

import httpx

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FONTS_DIR = PROJECT_ROOT / ".fonts"

FONT_URLS = {
    "NotoSans-Regular.ttf": (
        "https://raw.githubusercontent.com/notofonts/noto-fonts/main/"
        "hinted/ttf/NotoSans/NotoSans-Regular.ttf"
    ),
    "NotoSansDevanagari-Regular.ttf": (
        "https://raw.githubusercontent.com/notofonts/noto-fonts/main/"
        "hinted/ttf/NotoSansDevanagari/NotoSansDevanagari-Regular.ttf"
    ),
}


def fetch_fonts(target_dir: Path = FONTS_DIR) -> bool:
    """Download OFL Noto fonts if missing. Returns True when both are available."""
    target_dir.mkdir(parents=True, exist_ok=True)
    all_ok = True
    for filename, url in FONT_URLS.items():
        dest = target_dir / filename
        if dest.is_file() and dest.stat().st_size > 0:
            print(f"Font already present: {dest.name}")
            continue
        try:
            resp = httpx.get(url, follow_redirects=True, timeout=20.0)
            resp.raise_for_status()
            dest.write_bytes(resp.content)
            print(f"Downloaded OFL font: {dest.name} ({len(resp.content)} bytes)")
        except Exception as exc:
            print(f"Warning: could not fetch {filename} ({type(exc).__name__}); PDF will use system fallback.")
            all_ok = False
    return all_ok


if __name__ == "__main__":
    fetch_fonts()
    sys.exit(0)

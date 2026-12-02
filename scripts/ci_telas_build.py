"""The build of ninho/telas (df-n8ac.56.2): `python3 scripts/ci_telas_build.py <dist>` exits 1 and says why
when the page does not ask for files the build holds, or its icons are not the two expected. dist/ is
no longer versioned, so this runs where a build exists (CI job telas-ninho, after `npm run build`)."""
import re
import sys
from pathlib import Path

ICONS = ["icone-180.png", "icone-64.png"]
ASSET = re.compile(r'(?:src|href)="\./(assets/[^"]+)"')
ICON = re.compile(r'<link rel="(?:icon|apple-touch-icon)"[^>]*href="\./([^"]+)"')


def problems(dist: Path) -> list[str]:
    page = dist / "index.html"
    if not page.is_file():
        return [f"{page} is missing: there is no build"]
    html = page.read_text(encoding="utf-8")
    asked = ASSET.findall(html)
    found = [] if asked else ["the page asks for no file under assets/"]
    found += [f"the page asks for {name}, which the build lacks" for name in asked if not (dist / name).is_file()]
    icons = sorted(ICON.findall(html))
    if icons != ICONS:
        found.append(f"the page's icons are {icons}, expected {ICONS}")
    found += [f"the icon {name} is not in the build" for name in ICONS if not (dist / name).is_file()]
    return found


if __name__ == "__main__":
    errors = problems(Path(sys.argv[1]))
    print("\n".join(errors))
    sys.exit(1 if errors else 0)

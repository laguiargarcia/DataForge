"""The build of ninho/telas (df-n8ac.56.2): exits 1 and says why when the page does not ask for files the
build holds, or its icons are not the two expected. dist/ is no longer versioned, so this runs where a
build exists. With no argument it checks the checkout's ninho/telas/dist (CI job telas-ninho, after
`npm run build`); with `--installed`, the TELAS folder of the `ninho` the running python imports (the
windows-smoke job, from another folder with the venv's python, so that is the installed wheel; the
script's own folder, not the checkout, is sys.path[0]). Any other argument is a usage error (exit 2)."""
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


def main(argv: list[str]) -> int:
    if argv == []:
        dist = Path(__file__).resolve().parent.parent / "ninho" / "telas" / "dist"
    elif argv == ["--installed"]:
        from ninho.servidor.app import TELAS  # noqa: PLC0415 -- only the smoke has an install to import
        dist = TELAS
    else:
        print("usage: ci_telas_build.py [--installed]", file=sys.stderr)
        return 2
    errors = problems(dist)
    print("\n".join(errors))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

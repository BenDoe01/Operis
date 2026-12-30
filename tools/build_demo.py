"""Generate the standalone fictitious-data demo from the tested frontend."""

from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
web = root / "web"
s = (
    (web / "index.html")
    .read_text()
    .replace('<html lang="fr">', '<html lang="fr" data-demo="1">')
    .replace(
        '<link rel="stylesheet" href="style.css">',
        "<style>" + (web / "style.css").read_text() + "</style>",
    )
    .replace(
        '<script src="i18n.js"></script>', "<script>" + (web / "i18n.js").read_text() + "</script>"
    )
    .replace(
        '<script src="planner.js"></script>',
        "<script>" + (web / "planner.js").read_text() + "</script>",
    )
    .replace(
        '<script src="app.js"></script>', "<script>" + (web / "app.js").read_text() + "</script>"
    )
)
lic = (root / "LICENSE.txt").read_text() + "\n\n" + (root / "licences/Cal-diy-MIT.md").read_text()
s = s.replace(
    "</body>",
    "<!-- Sources correspondantes dans Operis-1.0.0.zip.\n"
    + lic.replace("--", "—")
    + "\n-->\n</body>",
)
Path(sys.argv[1] if len(sys.argv) > 1 else root / "demo.html").write_text(s)

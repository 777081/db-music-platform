import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "src" / "backend" / "app"
sys.path.insert(0, str(APP))

project = "Sklep muzyczny"
extensions = [
    "sphinx.ext.autodoc",
    "sphinxcontrib.autohttp.flask",
]

html_theme = 'bizstyle'

html_theme_options = {
    'sidebarwidth': '350px',
    'rightsidebar': False,
}
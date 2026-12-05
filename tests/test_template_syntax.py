from pathlib import Path

from jinja2 import Environment


ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "app" / "templates"


def test_auth_template_parses_as_valid_jinja():
    source = (TEMPLATES / "auth.html").read_text(encoding="utf-8")
    Environment().parse(source)


def test_main_template_parses_as_valid_jinja():
    source = (TEMPLATES / "index.html").read_text(encoding="utf-8")
    Environment().parse(source)

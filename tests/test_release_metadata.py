from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[1]
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
ANDROID_VERSION = (ROOT / "android" / "VERSION").read_text(encoding="utf-8").strip()
README = (ROOT / "README.md").read_text(encoding="utf-8")
COMPOSE = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")
ANDROID_README = (ROOT / "android" / "README.md").read_text(encoding="utf-8")
STATUS = json.loads((ROOT / "app/static/vendor/chartjs-build-status.json").read_text(encoding="utf-8"))
QUOTE_WORKFLOW = (ROOT / ".github/workflows/quote-worker-validation.yml").read_text(encoding="utf-8")


def test_release_metadata_uses_version_file_as_single_source_of_truth():
    assert re.fullmatch(r"\d+\.\d+\.\d+", VERSION)
    assert "## Principais recursos" in README
    assert "Destaques da versão" not in README
    assert "Versão " not in README
    assert "Lonely Wallet v" not in README
    assert f'version: "{VERSION}"' in COMPOSE
    assert COMPOSE.count(f"v={VERSION}") == 2
    assert f'ARG APP_VERSION={VERSION}' in DOCKERFILE
    assert 'org.opencontainers.image.version="${APP_VERSION}"' in DOCKERFILE
    assert re.fullmatch(r"\d+\.\d+\.\d+", ANDROID_VERSION)
    assert f"**Cliente Android:** v{ANDROID_VERSION}" in ANDROID_README
    assert f"**Servidor compatível:** v{VERSION}" in ANDROID_README
    assert f"**Release do servidor que contém o APK:** v{VERSION}" in ANDROID_README
    assert STATUS["application_version"] == VERSION
    assert 'SOURCE_VERSION=' in QUOTE_WORKFLOW
    assert 'path: ${{ env.SOURCE_ZIP }}' in QUOTE_WORKFLOW


def test_release_metadata_contains_no_previous_current_release_version():
    assert "6.1.38" not in COMPOSE
    assert "Destaques da versão" not in README
    assert STATUS["application_version"] != "6.1.4"

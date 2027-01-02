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
RELEASE_WORKFLOW = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
RELEASE_NOTES = (ROOT / "docs" / f"RELEASE-NOTES-v{VERSION}.md").read_text(encoding="utf-8")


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


def test_current_release_notes_follow_the_full_technical_history_format():
    assert RELEASE_NOTES.startswith(f"# Lonely Wallet v{VERSION}")
    for heading in (
        "## 📚 Evolução desde a v7.0.44",
        "## 1. 🧾 Nova página Imposto de Renda",
        "## 2. 🔄 Pluggy: sincronização retomável e conciliação",
        "## 3. 💸 Proventos: amortizações e detalhes por ativo",
        "## 4. 📈 Cotações, histórico e rentabilidade",
        "## 7. 🔐 Segurança, validação e integridade dos dados",
        "## 9. 🧪 Testes e validação",
        "## ✅ Resumo da versão",
    ):
        assert heading in RELEASE_NOTES
    assert "Commit de referência da release" in RELEASE_NOTES
    assert f"Cliente Android:** v{ANDROID_VERSION}" in RELEASE_NOTES


def test_release_workflow_uses_versioned_notes_and_can_edit_existing_release():
    assert 'NOTES_SOURCE="docs/RELEASE-NOTES-v${SERVER_VERSION}.md"' in RELEASE_WORKFLOW
    assert 'gh release edit "$TAG"' in RELEASE_WORKFLOW
    assert 'gh release create "$TAG"' in RELEASE_WORKFLOW
    assert "preservar os downloads imutáveis" in RELEASE_WORKFLOW
    assert 'gh release upload "$TAG" dist/RELEASE-NOTES.md --clobber' in RELEASE_WORKFLOW
    assert "dist/RELEASE-NOTES.md \\" in RELEASE_WORKFLOW

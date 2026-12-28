from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUTH = (ROOT / "app/templates/auth.html").read_text(encoding="utf-8")


def test_auth_template_contains_no_accidental_jinja_comment_opener():
    assert "{#" not in AUTH


def test_login_hover_reduced_motion_rule_is_safe_inside_jinja_template():
    css = AUTH.split(
        "/* Mesmo destaque de hover azul usado nos botões do Lonely Wallet. */",
        1,
    )[1].split("</style>", 1)[0]
    assert "@media(prefers-reduced-motion:reduce){ #submit{" in css
    assert "#submit:hover:not(:disabled)" in css
    assert "#submit:focus-visible" in css

"""Frontend, WCAG 2.1 AA, responsive asset budget, and XSS safety checks."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

STATIC_DIR = Path("app/static")
CSS_FILES = ("tokens.css", "base.css", "components.css", "pages.css")
JS_FILES = ("api.js", "ui.js", "bot.js", "app.js")
HTML_TEMPLATES = ("index.html", "404.html", "error.html")


def test_modular_static_assets_served_and_under_budget(client: TestClient) -> None:
    """All CSS/JS modules load 200 OK, root/error templates work, and assets < 300 KB."""
    root = client.get("/")
    assert root.status_code == 200
    assert 'href="#main-content"' in root.text

    for css_name in CSS_FILES:
        resp = client.get(f"/static/css/{css_name}")
        assert resp.status_code == 200
    for js_name in JS_FILES:
        resp = client.get(f"/static/js/{js_name}")
        assert resp.status_code == 200

    total_bytes = sum(p.stat().st_size for p in STATIC_DIR.rglob("*") if p.is_file())
    assert total_bytes < 300 * 1024

    nf_html = client.get("/missing-ui-route")
    assert nf_html.status_code == 404
    assert "Page Not Found" in nf_html.text

    nf_api = client.get("/api/missing-api-route")
    assert nf_api.status_code == 404
    assert "detail" in nf_api.json()


def test_html_templates_accessibility_and_csp_compliance() -> None:
    """Every template has lang, one h1, labelled inputs, img alt text, and no inline handlers."""
    for name in HTML_TEMPLATES:
        html = (STATIC_DIR / name).read_text(encoding="utf-8")
        assert '<html lang="en">' in html
        h1_count = len(re.findall(r"<h1\b", html))
        assert h1_count == 1, f"{name} must contain exactly one <h1>, found {h1_count}"
        assert "<main" in html

        # No inline event handlers (onclick=, onload=, etc.)
        assert not re.search(r"\son[a-z]+\s*=", html, re.IGNORECASE)

        # Every <img> must have non-empty alt text
        for img_tag in re.findall(r"<img\b[^>]*>", html, re.IGNORECASE):
            assert re.search(r'alt="[^"]+"', img_tag), f"Missing alt in {name}: {img_tag}"

        # Every <input>, <select>, <textarea> must have an id paired with <label for="...">
        controls = re.findall(r"<(?:input|select|textarea)\b[^>]*>", html, re.IGNORECASE)
        labels_for = set(re.findall(r'<label[^>]+for="([^"]+)"', html, re.IGNORECASE))
        wrapped_inputs = set(
            re.findall(r'<label[^>]*>\s*<input\b[^>]+id="([^"]+)"', html, re.IGNORECASE)
        )
        for ctrl in controls:
            id_match = re.search(r'id="([^"]+)"', ctrl)
            assert id_match is not None, f"Control missing id in {name}: {ctrl}"
            cid = id_match.group(1)
            assert cid in labels_for or cid in wrapped_inputs, (
                f"Unlabelled control id={cid} in {name}"
            )


def test_static_js_avoids_innerhtml_and_checks_docs() -> None:
    """No JS module uses innerHTML, and required UI/accessibility docs exist."""
    for js_name in JS_FILES:
        content = (STATIC_DIR / "js" / js_name).read_text(encoding="utf-8")
        assert "innerHTML" not in content

    css_tokens = (STATIC_DIR / "css" / "tokens.css").read_text(encoding="utf-8")
    assert '[data-theme="dark"]' in css_tokens
    css_base = (STATIC_DIR / "css" / "base.css").read_text(encoding="utf-8")
    assert "prefers-reduced-motion" in css_base

    assert Path("docs/accessibility-checklist.md").is_file()
    assert Path("docs/ui-components.md").is_file()


def test_responsive_breakpoints_and_auth_first_ui_features() -> None:
    """Verify responsive breakpoints, overflow protection, strength meter, and motion rules."""
    pages_css = (STATIC_DIR / "css" / "pages.css").read_text(encoding="utf-8")
    base_css = (STATIC_DIR / "css" / "base.css").read_text(encoding="utf-8")
    components_css = (STATIC_DIR / "css" / "components.css").read_text(encoding="utf-8")
    index_html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")

    assert "overflow-x: hidden;" in base_css
    for bp in ("480px", "768px", "1024px", "1280px"):
        assert bp in pages_css, f"Missing responsive breakpoint {bp} in pages.css"

    assert "strength-meter" in components_css and "strength-meter" in index_html
    assert "progress-track" in components_css and "progress-track" in index_html
    assert "auth-stage" in pages_css and "auth-stage" in index_html
    assert "stagger-card" in base_css and "stagger-card" in index_html

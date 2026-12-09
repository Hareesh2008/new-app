"""Tests for Phase (e) frontend serving, WCAG 2.1 AA landmarks, and safe JS practices."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient


def test_root_and_static_assets_served(client: TestClient) -> None:
    """Frontend HTML, CSS, JS, and metadata endpoint are served cleanly."""
    root = client.get("/")
    assert root.status_code == 200
    html = root.text
    assert 'href="#main-content"' in html
    assert 'aria-live="polite"' in html
    assert 'aria-live="assertive"' in html
    assert "<main" in html and "<nav" in html and "<header" in html

    css = client.get("/static/styles.css")
    assert css.status_code == 200
    assert "prefers-reduced-motion" in css.text
    assert ":focus-visible" in css.text

    js = client.get("/static/app.js")
    assert js.status_code == 200
    assert "innerHTML" not in js.text
    assert "textContent" in js.text

    meta = client.get("/api/meta")
    assert meta.status_code == 200
    assert "library" in meta.json()["locations"]
    assert "wallet" in meta.json()["categories"]

    not_found_html = client.get("/nonexistent-page")
    assert not_found_html.status_code == 404
    assert "Page Not Found" in not_found_html.text

    not_found_api = client.get("/api/nonexistent-endpoint")
    assert not_found_api.status_code == 404
    assert "detail" in not_found_api.json()

    assert Path("docs/accessibility-checklist.md").is_file()


def test_no_unwanted_innerhtml_in_static_js() -> None:
    """Static JS avoids innerHTML to eliminate DOM XSS vectors."""
    js_path = Path("app/static/app.js")
    content = js_path.read_text(encoding="utf-8")
    assert "innerHTML" not in content

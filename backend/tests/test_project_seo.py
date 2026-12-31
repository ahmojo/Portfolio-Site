from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from app.db import DEFAULT_CONTENT
from app.main import app
from app.project_seo import meta_description, render_project_html


CONTENT = {
    "projects": [
        {
            "slug": "regal-erkennung",
            "title": "Regal-Erkennung für KMU",
            "desc": 'Hackathon-Prototyp mit <b style="color:var(--acc)">YOLOv11n-cls</b> für kleine Betriebe.',
            "stack": "Python",
            "content": "Deutsch",
            "badges": [],
        }
    ],
    "translations": {
        "en": {
            "projects": [
                {
                    "slug": "regal-erkennung",
                    "title": "Shelf recognition for SMEs",
                    "desc": "A hackathon prototype for small businesses.",
                    "stack": "Python",
                    "content": "English",
                    "badges": [],
                }
            ]
        }
    },
}


def test_default_languages_include_go_and_typescript():
    languages = next(
        row["items"] for row in DEFAULT_CONTENT["skills"] if row["key"] == "languages"
    )
    assert languages == [
        "Python",
        "C#",
        "JavaScript",
        "HTML/CSS",
        "Go",
        "TypeScript",
    ]


def test_project_page_server_renders_german_seo_tags():
    with patch("app.project_seo.load_content", return_value=CONTENT):
        response = TestClient(app).get("/p/regal-erkennung")

    assert response.status_code == 200
    html = response.text
    assert "<html lang=\"de\">" in html
    assert "<title>Regal-Erkennung für KMU · Ahmet</title>" in html
    assert 'name="description"' in html
    assert "Hackathon-Prototyp mit YOLOv11n-cls für kleine Betriebe." in html
    assert 'rel="canonical" href="https://ahmet-portfolio.ch/p/regal-erkennung"' in html
    assert 'property="og:title" content="Regal-Erkennung für KMU · Ahmet"' in html
    assert 'property="og:description"' in html
    assert 'name="twitter:card" content="summary_large_image"' in html
    assert 'name="twitter:title" content="Regal-Erkennung für KMU · Ahmet"' in html
    assert "Project · Portfolio" not in html
    assert '<div class="loading">loading project…</div>' not in html
    assert "<h1>Regal-Erkennung für KMU</h1>" in html
    assert "<script src=\"/api/analytics/client.js\" defer></script>" in html


def test_project_page_server_renders_english_seo_tags():
    with patch("app.project_seo.load_content", return_value=CONTENT):
        response = TestClient(app).get("/p/regal-erkennung?lang=en")

    html = response.text
    assert "<html lang=\"en\">" in html
    assert "<title>Shelf recognition for SMEs · Ahmet</title>" in html
    assert "A hackathon prototype for small businesses." in html
    assert (
        'rel="canonical" href="https://ahmet-portfolio.ch/p/regal-erkennung?lang=en"'
        in html
    )
    assert 'property="og:locale" content="en_US"' in html
    assert "<h1>Shelf recognition for SMEs</h1>" in html
    assert "← back to portfolio" in html


def test_unknown_project_page_keeps_generic_template():
    with patch("app.project_seo.load_content", return_value=CONTENT):
        response = TestClient(app).get("/p/does-not-exist")

    assert response.status_code == 200
    assert "<title>Project · Portfolio</title>" in response.text
    assert "loading project" in response.text


def test_seo_renderer_escapes_markup_in_titles():
    html = render_project_html(
        (
            '<html lang="de"><head><title>Project · Portfolio</title></head>'
            '<body><div class="wrap" id="root">'
            '<div class="loading">loading project…</div></div></body></html>'
        ),
        slug="x",
        lang="de",
        project={"title": 'Regal & "KMU"', "desc": 'Say "hello" & more'},
    )
    assert "<title>Regal &amp; &quot;KMU&quot; · Ahmet</title>" in html
    assert 'content="Say &quot;hello&quot; &amp; more"' in html
    assert "<h1>Regal &amp; &quot;KMU&quot;</h1>" in html


def test_meta_description_strips_tags_and_limits_length():
    text = meta_description("<b>Hello</b> " + ("world " * 80), limit=40)
    assert "<b>" not in text
    assert text.endswith("…")
    assert len(text) <= 40

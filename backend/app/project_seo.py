"""Server-render project detail pages for crawlers and link previews."""
from __future__ import annotations

import html
import re
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse

from .config import settings
from .db import load_content

_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")
_TITLE_RE = re.compile(r"<title>.*?</title>", re.IGNORECASE | re.DOTALL)
_HTML_LANG_RE = re.compile(r"<html\b[^>]*>", re.IGNORECASE)
_LOADING_RE = re.compile(
    r'<div class="wrap" id="root">\s*<div class="loading">.*?</div>\s*</div>',
    re.IGNORECASE | re.DOTALL,
)


def request_lang(request: Request) -> str:
    lang = (request.query_params.get("lang") or "").strip().lower()
    return "en" if lang == "en" else "de"


def plain_text(value: str) -> str:
    text = html.unescape(_TAG_RE.sub(" ", value or ""))
    return _SPACE_RE.sub(" ", text).strip()


def meta_description(value: str, limit: int = 180) -> str:
    text = plain_text(value)
    if len(text) <= limit:
        return text
    clipped = text[: limit - 1].rsplit(" ", 1)[0].rstrip(".,;:")
    return (clipped or text[: limit - 1]).rstrip() + "…"


def site_origin() -> str:
    hostname = (settings.analytics_hostname or "ahmet-portfolio.ch").strip().rstrip(".")
    return f"https://{hostname}"


def find_project(slug: str, lang: str = "de") -> dict | None:
    data = load_content()
    for project in data.get("projects", []):
        if project.get("slug") == slug:
            return localize_project(dict(project), data, lang)
    return None


def localize_project(project: dict, data: dict, lang: str) -> dict:
    result = dict(project)
    if lang != "en":
        return result

    translations = data.get("translations", {})
    english = translations.get("en", {}) if isinstance(translations, dict) else {}
    english = english if isinstance(english, dict) else {}
    translated = next(
        (
            item
            for item in english.get("projects", [])
            if isinstance(item, dict) and item.get("slug") == project.get("slug")
        ),
        None,
    )
    if not isinstance(translated, dict):
        return result

    for field in ("title", "desc", "stack", "content"):
        if isinstance(translated.get(field), str):
            result[field] = translated[field]
    if isinstance(translated.get("badges"), list):
        result["badges"] = [
            {
                **badge,
                **(
                    {"label": translated["badges"][index]["label"]}
                    if index < len(translated["badges"])
                    and isinstance(translated["badges"][index], dict)
                    and isinstance(translated["badges"][index].get("label"), str)
                    else {}
                ),
            }
            for index, badge in enumerate(result.get("badges", []))
            if isinstance(badge, dict)
        ]
    result["_localized"] = "en"
    return result


def canonical_url(slug: str, lang: str) -> str:
    url = f"{site_origin()}/p/{slug}"
    return f"{url}?lang=en" if lang == "en" else url


def seo_tags(*, slug: str, lang: str, title: str, description: str) -> str:
    origin = site_origin()
    page_url = canonical_url(slug, lang)
    de_url = canonical_url(slug, "de")
    en_url = canonical_url(slug, "en")
    image = f"{origin}/og.png?v=20260705"
    locale = "en_US" if lang == "en" else "de_CH"
    alt_locale = "de_CH" if lang == "en" else "en_US"
    safe_title = html.escape(title, quote=True)
    safe_description = html.escape(description, quote=True)
    safe_url = html.escape(page_url, quote=True)
    safe_image = html.escape(image, quote=True)
    return "\n".join(
        [
            f'<meta name="description" content="{safe_description}" />',
            f'<link rel="canonical" href="{safe_url}" />',
            f'<link rel="alternate" hreflang="de" href="{html.escape(de_url, quote=True)}" />',
            f'<link rel="alternate" hreflang="en" href="{html.escape(en_url, quote=True)}" />',
            f'<link rel="alternate" hreflang="x-default" href="{html.escape(de_url, quote=True)}" />',
            '<meta property="og:type" content="article" />',
            f'<meta property="og:url" content="{safe_url}" />',
            f'<meta property="og:title" content="{safe_title}" />',
            f'<meta property="og:description" content="{safe_description}" />',
            f'<meta property="og:image" content="{safe_image}" />',
            f'<meta property="og:locale" content="{locale}" />',
            f'<meta property="og:locale:alternate" content="{alt_locale}" />',
            '<meta name="twitter:card" content="summary_large_image" />',
            f'<meta name="twitter:title" content="{safe_title}" />',
            f'<meta name="twitter:description" content="{safe_description}" />',
            f'<meta name="twitter:image" content="{safe_image}" />',
        ]
    )


def ssr_body(*, lang: str, title: str, description: str) -> str:
    back = "← back to portfolio" if lang == "en" else "← zurück zum Portfolio"
    return (
        '<div class="wrap" id="root">\n'
        f'    <a class="back" href="/">{html.escape(back)}</a>\n'
        f"    <h1>{html.escape(title)}</h1>\n"
        f'    <p class="lede">{html.escape(description)}</p>\n'
        "  </div>"
    )


def render_project_html(template: str, *, slug: str, lang: str, project: dict) -> str:
    title = plain_text(str(project.get("title") or "Project")) or "Project"
    description = meta_description(str(project.get("desc") or title))
    page_title = f"{title} · Ahmet"
    html_out = _HTML_LANG_RE.sub(f'<html lang="{lang}">', template, count=1)
    html_out = _TITLE_RE.sub(
        f"<title>{html.escape(page_title)}</title>", html_out, count=1
    )
    tags = seo_tags(slug=slug, lang=lang, title=page_title, description=description)
    if "</head>" in html_out:
        html_out = html_out.replace("</head>", f"{tags}\n</head>", 1)
    html_out = _LOADING_RE.sub(
        ssr_body(lang=lang, title=title, description=plain_text(str(project.get("desc") or ""))),
        html_out,
        count=1,
    )
    return html_out


def project_page_response(
    template_path: Path,
    *,
    slug: str,
    lang: str,
    analytics_script: str | None = None,
) -> HTMLResponse | None:
    project = find_project(slug, lang)
    if project is None:
        return None
    html_out = render_project_html(
        template_path.read_text(encoding="utf-8"),
        slug=slug,
        lang=lang,
        project=project,
    )
    if analytics_script:
        tag = f'<script src="{analytics_script}" defer></script>'
        if tag not in html_out:
            html_out = html_out.replace("</body>", f"{tag}\n</body>", 1)
    return HTMLResponse(html_out)

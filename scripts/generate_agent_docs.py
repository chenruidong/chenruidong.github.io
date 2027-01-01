#!/usr/bin/env python3
"""Generate agent-friendly Markdown, JSON, robots.txt, and sitemap.xml from index.html.

Single source of truth: index.html (+ slides/index.html).
Zero external dependencies (Python 3 standard library only).

Usage:
    python3 scripts/generate_agent_docs.py          # write all generated files
    python3 scripts/generate_agent_docs.py --check  # verify files are up to date
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote

SITE_URL = "https://ruidongchen.com"
REPO_ROOT = Path(__file__).resolve().parent.parent


class Node:
    def __init__(self, tag: str, attrs: dict[str, str], parent: "Node | None" = None):
        self.tag = tag
        self.attrs = attrs
        self.parent = parent
        self.children: list[Node | str] = []

    @property
    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").split())

    def has_class(self, cls: str) -> bool:
        return cls in self.classes

    def find_all(self, predicate) -> list["Node"]:
        out: list[Node] = []
        for ch in self.children:
            if isinstance(ch, Node):
                if predicate(ch):
                    out.append(ch)
                out.extend(ch.find_all(predicate))
        return out

    def find(self, predicate) -> "Node | None":
        for ch in self.children:
            if isinstance(ch, Node):
                if predicate(ch):
                    return ch
                found = ch.find(predicate)
                if found is not None:
                    return found
        return None

    def text(self, lang: str = "en") -> str:
        skip_cls = "lang-zh" if lang == "en" else "lang-en"
        parts: list[str] = []

        def walk(n: Node | str) -> None:
            if isinstance(n, str):
                parts.append(n)
                return
            if n.tag in ("script", "style", "noscript"):
                return
            if n.has_class(skip_cls):
                return
            for ch in n.children:
                walk(ch)

        walk(self)
        raw = "".join(parts)
        return re.sub(r"\s+", " ", raw).strip()


VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}


class DOMBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("document", {})
        self.current = self.root

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k: (v if v is not None else "") for k, v in attrs}
        node = Node(tag, attr_map, parent=self.current)
        self.current.children.append(node)
        if tag not in VOID_TAGS:
            self.current = node

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k: (v if v is not None else "") for k, v in attrs}
        node = Node(tag, attr_map, parent=self.current)
        self.current.children.append(node)

    def handle_endtag(self, tag: str) -> None:
        node: Node | None = self.current
        while node is not None and node.tag != tag:
            node = node.parent
        if node is not None and node.parent is not None:
            self.current = node.parent

    def handle_data(self, data: str) -> None:
        self.current.children.append(data)


def parse_html(path: Path) -> Node:
    parser = DOMBuilder()
    parser.feed(path.read_text(encoding="utf-8"))
    parser.close()
    return parser.root


def abs_url(href: str, base_prefix: str = "") -> str:
    if not href:
        return ""
    if href.startswith(("http://", "https://", "mailto:")):
        return href
    if href.startswith("#"):
        return f"{SITE_URL}/{href}"
    rel = href.lstrip("/")
    if base_prefix and not href.startswith("/"):
        rel = f"{base_prefix.strip('/')}/{rel}"
    encoded = quote(rel, safe="/:@!$&'()*+,;=-._~?#")
    return f"{SITE_URL}/{encoded}"


def extract_site_data() -> dict:
    doc = parse_html(REPO_ROOT / "index.html")

    # Hero / About
    hero = doc.find(lambda n: n.tag == "section" and n.attrs.get("id") == "cognitive-flexibility")
    assert hero is not None, "Missing #cognitive-flexibility hero section"
    name_en = hero.find(lambda n: n.tag == "h1").text("en")
    name_zh = hero.find(lambda n: n.tag == "h1").text("zh")
    tagline_en = hero.find(lambda n: n.has_class("eyebrow")).text("en")
    tagline_zh = hero.find(lambda n: n.has_class("eyebrow")).text("zh")
    bio_en = hero.find(lambda n: n.has_class("hero-copy")).text("en")
    bio_zh = hero.find(lambda n: n.has_class("hero-copy")).text("zh")
    profile_ps = hero.find(lambda n: n.has_class("profile-details")).find_all(lambda n: n.tag == "p")
    affiliation_en = profile_ps[0].text("en")
    affiliation_zh = profile_ps[0].text("zh")
    email_obfuscated = profile_ps[1].text("en")
    photo_img = hero.find(lambda n: n.has_class("profile-photo"))
    photo_url = abs_url(photo_img.attrs.get("src", ""))

    # Footer social links
    footer_links_node = doc.find(lambda n: n.has_class("footer-links"))
    assert footer_links_node is not None, "Missing .footer-links"
    links = []
    for child in footer_links_node.children:
        if not isinstance(child, Node) or not child.has_class("social-link"):
            continue
        label = child.attrs.get("aria-label") or child.attrs.get("title", "")
        if child.tag == "a":
            links.append({"label": label, "url": child.attrs.get("href", "")})
        else:
            links.append({"label": label, "value": child.attrs.get("title", "")})

    # Research areas
    research_view = doc.find(lambda n: n.attrs.get("data-view") == "research")
    assert research_view is not None, "Missing research view"
    tab_titles = {}
    for tab in research_view.find_all(lambda n: n.has_class("research-area-tab")):
        key = tab.attrs.get("data-area-tab", "")
        strong = tab.find(lambda n: n.tag == "strong")
        tab_titles[key] = {
            "en": strong.text("en") if strong else key,
            "zh": strong.text("zh") if strong else key,
        }

    research_areas = []
    for panel in research_view.find_all(lambda n: n.has_class("research-detail-panel")):
        key = panel.attrs.get("data-area-panel", "")
        copy_div = panel.find(lambda n: n.has_class("research-detail-copy"))
        h3 = copy_div.find(lambda n: n.tag == "h3")
        paras = copy_div.find_all(lambda n: n.tag == "p")
        papers = []
        for ptab in panel.find_all(lambda n: n.has_class("paper-tab")):
            meta = ptab.find(lambda n: n.has_class("paper-tab-meta")).text("en")
            title = ptab.find(lambda n: n.has_class("paper-tab-title")).text("en")
            papers.append({
                "title": title,
                "venue": meta,
                "pdf_url": abs_url(ptab.attrs.get("href", "")),
            })
        support_links = []
        for sl in panel.find_all(lambda n: n.has_class("support-link")):
            support_links.append({
                "label_en": sl.text("en"),
                "label_zh": sl.text("zh"),
                "url": abs_url(sl.attrs.get("href", "")),
            })
        research_areas.append({
            "id": key,
            "area_en": tab_titles.get(key, {}).get("en", key),
            "area_zh": tab_titles.get(key, {}).get("zh", key),
            "heading_en": h3.text("en"),
            "heading_zh": h3.text("zh"),
            "paragraphs_en": [p.text("en") for p in paras],
            "paragraphs_zh": [p.text("zh") for p in paras],
            "papers": papers,
            "support_links": support_links,
        })

    # News
    news_view = doc.find(lambda n: n.attrs.get("data-view") == "news")
    assert news_view is not None, "Missing news view"
    news_items = []
    for item in news_view.find_all(lambda n: n.has_class("news-item")):
        t = item.find(lambda n: n.tag == "time")
        p = item.find(lambda n: n.tag == "p")
        item_links = []
        for a in item.find_all(lambda n: n.tag == "a" and n.has_class("news-link")):
            if a.has_class("lang-zh"):
                continue
            item_links.append({
                "label": a.text("en"),
                "url": abs_url(a.attrs.get("href", "")),
            })
        news_items.append({
            "date": t.attrs.get("datetime", t.text("en")) if t else "",
            "date_display": t.text("en") if t else "",
            "text_en": p.text("en") if p else "",
            "text_zh": p.text("zh") if p else "",
            "links": item_links,
        })

    # Open-source apps (GitHub tab)
    github_view = doc.find(lambda n: n.attrs.get("data-view") == "github")
    assert github_view is not None, "Missing github view"
    apps = []
    for card in github_view.find_all(lambda n: n.has_class("app-card")):
        title_link = card.find(lambda n: n.tag == "h3").find(lambda n: n.tag == "a")
        tag_node = card.find(lambda n: n.has_class("app-card-tag"))
        summary_node = card.find(lambda n: n.has_class("app-card-summary"))
        img_node = card.find(lambda n: n.tag == "img" and not n.has_class("lang-zh"))
        app_name_en = title_link.text("en")
        app_name_zh = title_link.text("zh")
        app_entry = {
            "name": app_name_en,
            "repo_url": title_link.attrs.get("href", ""),
            "platforms": tag_node.text("en") if tag_node else "",
            "image_url": abs_url(img_node.attrs.get("src", "")) if img_node else "",
            "image_alt": img_node.attrs.get("alt", "") if img_node else "",
            "summary_en": summary_node.text("en") if summary_node else "",
            "summary_zh": summary_node.text("zh") if summary_node else "",
        }
        if app_name_zh and app_name_zh != app_name_en:
            app_entry["name_zh"] = app_name_zh
        apps.append(app_entry)

    # CV
    cv_view = doc.find(lambda n: n.attrs.get("data-view") == "cv")
    assert cv_view is not None, "Missing cv view"
    cv_doc = cv_view.find(lambda n: n.has_class("cv-document"))
    cv_pdf_link = cv_doc.find(lambda n: n.tag == "a" and n.attrs.get("href", "").endswith(".pdf"))
    cv_pdf_url = abs_url(cv_pdf_link.attrs["href"]) if cv_pdf_link else ""

    cv_contact = {}
    contact_dl = cv_doc.find(lambda n: n.has_class("cv-contact"))
    for div in contact_dl.find_all(lambda n: n.tag == "div"):
        dt = div.find(lambda n: n.tag == "dt")
        dd = div.find(lambda n: n.tag == "dd")
        if dt and dd:
            cv_contact[dt.text("en").lower()] = dd.text("en")

    cv_sections = []
    for sec in cv_doc.find_all(lambda n: n.tag == "section" and n.has_class("cv-section")):
        sec_title = sec.find(lambda n: n.tag == "h3").text("en")
        # Handle subsections (like Talks / Posters inside Presentations)
        groups = []
        current_group_title = None
        for child in sec.children:
            if not isinstance(child, Node):
                continue
            if child.tag == "h4" and child.has_class("cv-subsection-title"):
                current_group_title = child.text("en")
            elif child.has_class("cv-list"):
                entries = []
                for entry in child.find_all(lambda n: n.has_class("cv-entry")):
                    meta_node = entry.find(lambda n: n.has_class("cv-entry-meta"))
                    body_node = entry.find(lambda n: n.has_class("cv-entry-body"))
                    meta_text = meta_node.text("en") if meta_node else ""
                    # Pair sequential h4 + p items inside cv-entry-body
                    items = []
                    cur_item: dict | None = None
                    for bch in body_node.children:
                        if not isinstance(bch, Node):
                            continue
                        if bch.tag == "h4":
                            if cur_item is not None:
                                items.append(cur_item)
                            a = bch.find(lambda n: n.tag == "a")
                            cur_item = {
                                "title": bch.text("en"),
                                "url": abs_url(a.attrs.get("href", "")) if a else None,
                                "details": [],
                            }
                        elif bch.tag == "p":
                            if cur_item is None:
                                cur_item = {"title": None, "url": None, "details": []}
                            cur_item["details"].append(bch.text("en"))
                    if cur_item is not None:
                        items.append(cur_item)
                    entries.append({"meta": meta_text, "items": items})
                groups.append({"subsection": current_group_title, "entries": entries})
        cv_sections.append({"title": sec_title, "groups": groups})

    # Slides
    slides = []
    slides_path = REPO_ROOT / "slides" / "index.html"
    if slides_path.exists():
        sdoc = parse_html(slides_path)
        for card in sdoc.find_all(lambda n: n.tag == "a" and n.has_class("deck-card")):
            title = card.find(lambda n: n.has_class("deck-title")).text("en")
            desc = card.find(lambda n: n.has_class("deck-desc")).text("en")
            badge = card.find(lambda n: n.has_class("badge"))
            slides.append({
                "title": title,
                "badge": badge.text("en") if badge else "",
                "description": desc,
                "url": abs_url(card.attrs.get("href", ""), base_prefix="slides"),
            })

    assert name_en == "Ruidong Chen", f"Unexpected person name: {name_en!r}"
    assert name_zh == "陈睿东", f"Unexpected Chinese person name: {name_zh!r}"

    return {
        "site_url": SITE_URL,
        "endpoints": {
            "home_html": f"{SITE_URL}/",
            "llms_txt": f"{SITE_URL}/llms.txt",
            "llms_full_txt": f"{SITE_URL}/llms-full.txt",
            "site_json": f"{SITE_URL}/site.json",
            "index_md": f"{SITE_URL}/index.md",
            "research_md": f"{SITE_URL}/research.md",
            "news_md": f"{SITE_URL}/news.md",
            "github_md": f"{SITE_URL}/github.md",
            "cv_md": f"{SITE_URL}/cv.md",
            "slides_html": f"{SITE_URL}/slides/",
            "sitemap_xml": f"{SITE_URL}/sitemap.xml",
        },
        "person": {
            "name": name_en,
            "name_zh": name_zh,
            "tagline": tagline_en,
            "tagline_zh": tagline_zh,
            "affiliation": affiliation_en,
            "affiliation_zh": affiliation_zh,
            "email": email_obfuscated,
            "photo_url": photo_url,
            "bio": bio_en,
            "bio_zh": bio_zh,
        },
        "links": links,
        "research": research_areas,
        "news": news_items,
        "apps": apps,
        "cv": {
            "pdf_url": cv_pdf_url,
            "contact": cv_contact,
            "sections": cv_sections,
        },
        "slides": slides,
    }


def render_research_md(data: dict) -> str:
    lines = [
        "# Research — Ruidong Chen",
        "",
        f"> {data['person']['tagline']}. {data['person']['bio']}",
        "",
        f"Web view: {SITE_URL}/#research-observation | Site index: {SITE_URL}/llms.txt",
        "",
    ]
    for i, area in enumerate(data["research"], 1):
        lines.append(f"## {i:02d}. {area['area_en']}")
        lines.append("")
        lines.append(f"### {area['heading_en']}")
        lines.append("")
        for p in area["paragraphs_en"]:
            lines.append(p)
            lines.append("")
        if area["papers"]:
            lines.append("**Selected papers**")
            for paper in area["papers"]:
                lines.append(f"- [{paper['title']}]({paper['pdf_url']}) ({paper['venue']})")
            lines.append("")
        if area["support_links"]:
            lines.append("**Related links**")
            for sl in area["support_links"]:
                lines.append(f"- [{sl['label_en']}]({sl['url']})")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_news_md(data: dict) -> str:
    lines = [
        "# News — Ruidong Chen",
        "",
        f"Web view: {SITE_URL}/#news | Site index: {SITE_URL}/llms.txt",
        "",
    ]
    for item in data["news"]:
        link_str = ""
        if item["links"]:
            parts = [f"[{l['label']}]({l['url']})" for l in item["links"]]
            link_str = " — " + " · ".join(parts)
        lines.append(f"- **{item['date']}**: {item['text_en']}{link_str}")
    lines.append("")
    return "\n".join(lines)


def render_github_md(data: dict) -> str:
    lines = [
        "# Open-Source Apps (GitHub) — Ruidong Chen",
        "",
        "> Local-first open-source apps built for research, writing, presentations, and everyday workflows.",
        "",
        f"- GitHub profile: https://github.com/chenruidong/",
        f"- Homebrew tap: https://github.com/chenruidong/homebrew-tap",
        f"- Web view: {SITE_URL}/#github",
        "",
    ]
    for app in data["apps"]:
        lines.append(f"## [{app['name']}]({app['repo_url']})")
        lines.append("")
        lines.append(f"- **Platforms**: {app['platforms']}")
        lines.append(f"- **Repository**: {app['repo_url']}")
        lines.append(f"- **Preview image**: {app['image_url']}")
        lines.append(f"- **What it does & problem solved**: {app['summary_en']}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_cv_md(data: dict) -> str:
    cv = data["cv"]
    lines = [
        "# Curriculum Vitae — Ruidong Chen",
        "",
        f"- **PDF**: {cv['pdf_url']}",
        f"- **Affiliation**: {data['person']['affiliation']}",
    ]
    for k, v in cv["contact"].items():
        lines.append(f"- **{k.capitalize()}**: {v}")
    lines.append(f"- **Web view**: {SITE_URL}/#cv")
    lines.append("")

    for sec in cv["sections"]:
        lines.append(f"## {sec['title']}")
        lines.append("")
        for grp in sec["groups"]:
            if grp["subsection"]:
                lines.append(f"### {grp['subsection']}")
                lines.append("")
            for entry in grp["entries"]:
                prefix = f"**{entry['meta']}** — " if entry["meta"] else ""
                for idx, item in enumerate(entry["items"]):
                    p = prefix if idx == 0 else ("  " if prefix else "")
                    title = item["title"]
                    if title and item["url"]:
                        title_md = f"[{title}]({item['url']})"
                    elif title:
                        title_md = title
                    else:
                        title_md = ""
                    details = " ".join(item["details"])
                    if title_md and details:
                        line = f"{title_md}. {details}" if not title_md.endswith(".") else f"{title_md} {details}"
                    else:
                        line = title_md or details
                    if idx == 0:
                        lines.append(f"- {prefix}{line}")
                    else:
                        lines.append(f"  - {line}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_index_md(data: dict) -> str:
    p = data["person"]
    lines = [
        f"# {p['name']} ({p['name_zh']})",
        "",
        f"> {p['tagline']} · {p['affiliation']}",
        "",
        p["bio"],
        "",
        f"- **Email**: {p['email']}",
        f"- **Website**: {SITE_URL}/",
        f"- **Full single-file Markdown for agents**: {SITE_URL}/llms-full.txt",
        f"- **Structured JSON**: {SITE_URL}/site.json",
        "",
        "## Sections",
        "",
        f"- [Research]({SITE_URL}/research.md) — Three core research areas and selected publications",
        f"- [News]({SITE_URL}/news.md) — Recent talks, publications, interviews, and podcast updates",
        f"- [GitHub / Open-Source Apps]({SITE_URL}/github.md) — Showcase of {len(data['apps'])} open-source apps",
        f"- [CV]({SITE_URL}/cv.md) — Full curriculum vitae ([PDF]({data['cv']['pdf_url']}))",
        f"- [Slides]({SITE_URL}/slides/) — Interactive talk decks",
        "",
        "## Recent News",
        "",
    ]
    for item in data["news"][:3]:
        lines.append(f"- **{item['date']}**: {item['text_en']}")
    lines.extend([
        "",
        "## Links",
        "",
    ])
    for l in data["links"]:
        if "url" in l:
            lines.append(f"- [{l['label']}]({l['url']})")
        else:
            lines.append(f"- {l['label']}: {l['value']}")
    lines.append("")
    return "\n".join(lines)


def render_llms_txt(data: dict) -> str:
    p = data["person"]
    lines = [
        f"# {p['name']}",
        "",
        f"> Personal academic and open-source software website of {p['name']} ({p['name_zh']}), Research Scientist at the {p['affiliation']}, studying how neural circuits generate flexible behavior from minimal experience and observation.",
        "",
        "Prefer plain Markdown or JSON? Start with [llms-full.txt](https://ruidongchen.com/llms-full.txt) for the complete site in a single Markdown file, or [site.json](https://ruidongchen.com/site.json) for structured data.",
        "",
        "## Core Pages (Markdown)",
        "",
        f"- [Overview]({SITE_URL}/index.md): Biography, research vision, affiliation, and contact links",
        f"- [Research]({SITE_URL}/research.md): Research areas (experience & observation in cingulate cortex, song learning & intrinsic motivation, multiple motivational drives) with paper PDFs",
        f"- [News]({SITE_URL}/news.md): Recent conferences, talks, publications, interviews, and podcast updates",
        f"- [Open-Source Apps (GitHub)]({SITE_URL}/github.md): Showcase of {len(data['apps'])} open-source apps with previews and one-sentence summaries",
        f"- [Curriculum Vitae]({SITE_URL}/cv.md): Education, full publication list, research experience, talks, posters, honors, and service",
        "",
        "## Complete & Structured Exports",
        "",
        f"- [Complete Site (Markdown)]({SITE_URL}/llms-full.txt): Full site content concatenated into one clean Markdown document",
        f"- [Structured Site Data (JSON)]({SITE_URL}/site.json): Machine-readable JSON of profile, research, news, apps, CV, slides, and links",
        f"- [Curriculum Vitae (PDF)]({data['cv']['pdf_url']}): Downloadable 2026 CV PDF",
        "",
        "## Open-Source Apps",
        "",
    ]
    for app in data["apps"]:
        lines.append(f"- [{app['name']}]({app['repo_url']}): {app['summary_en']}")
    lines.extend([
        "",
        "## Selected Publications (PDF)",
        "",
    ])
    for area in data["research"]:
        for paper in area["papers"]:
            lines.append(f"- [{paper['title']}]({paper['pdf_url']}): {paper['venue']}")
    if data["slides"]:
        lines.extend(["", "## Slides", ""])
        for slide in data["slides"]:
            lines.append(f"- [{slide['title']}]({slide['url']}): {slide['description']}")
    lines.extend([
        "",
        "## Optional",
        "",
        f"- [GitHub Profile](https://github.com/chenruidong/): All public repositories",
        f"- [Homebrew Tap](https://github.com/chenruidong/homebrew-tap): Homebrew formulas and casks for Ruidong's apps",
        f"- [Sitemap]({SITE_URL}/sitemap.xml): XML sitemap of pages, Markdown exports, and PDFs",
        "",
    ])
    return "\n".join(lines)


def render_llms_full_txt(data: dict) -> str:
    p = data["person"]
    parts = [
        f"# {p['name']} ({p['name_zh']}) — Complete Site Content",
        "",
        f"> {p['tagline']} · {p['affiliation']}",
        "",
        f"Canonical URL: {SITE_URL}/",
        f"Index: {SITE_URL}/llms.txt | JSON: {SITE_URL}/site.json",
        "",
        "---",
        "",
        "## About",
        "",
        p["bio"],
        "",
        f"- **Affiliation**: {p['affiliation']}",
        f"- **Email**: {p['email']}",
        f"- **Photo**: {p['photo_url']}",
        "",
        "---",
        "",
        render_research_md(data).strip(),
        "",
        "---",
        "",
        render_news_md(data).strip(),
        "",
        "---",
        "",
        render_github_md(data).strip(),
        "",
        "---",
        "",
        render_cv_md(data).strip(),
        "",
    ]
    if data["slides"]:
        parts.extend(["---", "", "# Slides", ""])
        for slide in data["slides"]:
            badge = f" ({slide['badge']})" if slide["badge"] else ""
            parts.append(f"- [{slide['title']}]({slide['url']}){badge}: {slide['description']}")
        parts.append("")
    parts.extend(["---", "", "# Profile & Social Links", ""])
    for l in data["links"]:
        if "url" in l:
            parts.append(f"- **{l['label']}**: {l['url']}")
        else:
            parts.append(f"- **{l['label']}**: {l['value']}")
    parts.append("")
    return "\n".join(parts)


def render_robots_txt() -> str:
    return (
        "# AI agents and crawlers are welcome.\n"
        f"# Concise Markdown index: {SITE_URL}/llms.txt\n"
        f"# Full Markdown content:  {SITE_URL}/llms-full.txt\n"
        f"# Structured JSON data:   {SITE_URL}/site.json\n"
        "\n"
        "User-agent: *\n"
        "Allow: /\n"
        "\n"
        f"Sitemap: {SITE_URL}/sitemap.xml\n"
    )


def render_sitemap_xml(data: dict) -> str:
    urls = [
        f"{SITE_URL}/",
        f"{SITE_URL}/llms.txt",
        f"{SITE_URL}/llms-full.txt",
        f"{SITE_URL}/site.json",
        f"{SITE_URL}/index.md",
        f"{SITE_URL}/research.md",
        f"{SITE_URL}/news.md",
        f"{SITE_URL}/github.md",
        f"{SITE_URL}/cv.md",
        f"{SITE_URL}/slides/",
    ]
    for slide in data["slides"]:
        if slide["url"] not in urls:
            urls.append(slide["url"])
    if data["cv"]["pdf_url"]:
        urls.append(data["cv"]["pdf_url"])
    for area in data["research"]:
        for paper in area["papers"]:
            if paper["pdf_url"] not in urls:
                urls.append(paper["pdf_url"])
    # Include any additional linked CV papers
    for sec in data["cv"]["sections"]:
        for grp in sec["groups"]:
            for entry in grp["entries"]:
                for item in entry["items"]:
                    if item["url"] and item["url"].startswith(SITE_URL) and item["url"] not in urls:
                        urls.append(item["url"])

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for u in urls:
        lines.append(f"  <url><loc>{html.escape(u)}</loc></url>")
    lines.append("</urlset>")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="Exit non-zero if any generated file is out of date.")
    args = ap.parse_args()

    data = extract_site_data()
    outputs: dict[Path, str] = {
        REPO_ROOT / "llms.txt": render_llms_txt(data),
        REPO_ROOT / "llms-full.txt": render_llms_full_txt(data),
        REPO_ROOT / "index.md": render_index_md(data),
        REPO_ROOT / "research.md": render_research_md(data),
        REPO_ROOT / "news.md": render_news_md(data),
        REPO_ROOT / "github.md": render_github_md(data),
        REPO_ROOT / "cv.md": render_cv_md(data),
        REPO_ROOT / "site.json": json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        REPO_ROOT / "robots.txt": render_robots_txt(),
        REPO_ROOT / "sitemap.xml": render_sitemap_xml(data),
    }

    stale: list[Path] = []
    for path, content in outputs.items():
        existing = path.read_text(encoding="utf-8") if path.exists() else None
        if existing != content:
            if args.check:
                stale.append(path)
            else:
                path.write_text(content, encoding="utf-8")
                print(f"wrote {path.relative_to(REPO_ROOT)} ({len(content.encode('utf-8'))} bytes)")
        elif not args.check:
            print(f"unchanged {path.relative_to(REPO_ROOT)}")

    if args.check:
        if stale:
            print("Out-of-date agent files:", ", ".join(str(p.relative_to(REPO_ROOT)) for p in stale), file=sys.stderr)
            return 1
        print("All agent-friendly files are up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

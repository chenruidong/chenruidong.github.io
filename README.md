# Ruidong Chen Website

Static personal site published via GitHub Pages at `https://ruidongchen.com/`.

## Files

- `index.html`: main single-page site (About, Research, News, GitHub showcase, CV)
- `styles.css`: site styles
- `slides/`: interactive talk decks
- `assets/images/apps/`: showcase visuals for open-source apps
- `scripts/generate_agent_docs.py`: generates all agent-readable files directly from `index.html` and `slides/index.html`
- `site-copy-review.md` / `site-copy-review-zh.md`: copy review decks

## Agent-friendly endpoints

Any AI agent or crawler can read the site cleanly without parsing HTML or executing JavaScript:

- `llms.txt`: concise Markdown site index (`https://ruidongchen.com/llms.txt`)
- `llms-full.txt`: complete site content in one Markdown file (`https://ruidongchen.com/llms-full.txt`)
- `site.json`: structured JSON export of profile, research, news, open-source apps, CV, slides, and links
- `index.md`, `research.md`, `news.md`, `github.md`, `cv.md`: per-section Markdown mirrors
- `robots.txt` & `sitemap.xml`: crawler discovery
- `<link rel="alternate" ...>` headers, Schema.org JSON-LD, and `<noscript>` full-content fallback in `index.html`

After editing `index.html` or `slides/index.html`, regenerate the agent files with:

```bash
python3 scripts/generate_agent_docs.py
```

Verify they are in sync with:

```bash
python3 scripts/generate_agent_docs.py --check
```

## Local preview

```bash
python3 -m http.server 4173
```

Then open `http://127.0.0.1:4173`.

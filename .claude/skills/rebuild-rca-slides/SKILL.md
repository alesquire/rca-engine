---
name: rebuild-rca-slides
description: Rebuild the Russian RCA Engine presentation from its Markdown sources. Use when asked to regenerate the cover, refresh a numbered slide, or rebuild all Markdown-backed slides.
---

# Rebuild RCA Engine slides

1. From the project root, run `node .claude/skills/rebuild-rca-slides/scripts/rebuild-slides.mjs 00` for the cover, `01` for the summary, `02` for architecture context, or omit the number to rebuild all slides with a Markdown source.
2. Use `--watch` for automatic rebuilds on save while the command is running. An optional slide number limits watch mode to that slide.
3. Edit the Markdown sources in `docs/rca-engine-ru-slides/` to regenerate the HTML slides. Keep links and diagram paths relative to the Markdown file. An image on its own line becomes a responsive figure.
   - Save presentation diagrams as `*.drawio.png` with the Draw.io diagram embedded, and link that same file from Markdown.
   - For a document panel, use the heading `## Документы проекта` and add the links below it, preferably as a list. The renderer places the panel at the bottom of the slide and resolves relative document paths against the [RCA Engine repository’s `main` branch](https://github.com/alesquire/rca-engine/tree/main).
   - Keep the document links supplied by the user. Leave model YAML links and other new references for the user to add.
4. A slide needs a same-named Markdown source and HTML page. If asked to convert an HTML-only slide, first migrate its content and verify that any embedded diagrams, tables and references survive the conversion. The renderer uses the HTML page's navigation and stylesheet and replaces its content section.
5. The rebuild also renders the single-page article to `article/index.html` with an external stylesheet and images under `article/assets/`.
6. Edit the article template and styles in `docs/rca-engine-ru-slides/`. Report the generated files or surface any build errors. Read the updated HTML to check larger layout or diagram changes.

The script uses Node.js and Marked. It resolves an installed Marked package or the copy bundled with the local Codex runtime. The build runs locally and uses UTF-8.

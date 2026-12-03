# RCA Engine slides

1. Open the [cover and contents](00-cover.html) in a browser.
2. Edit the Markdown file that matches each slide number.
   1. Add diagrams with a relative Markdown image path.
   2. Put source links under the project documents heading to render them as GitHub links.
   3. Ask Codex to rebuild the slide or start the command below to rebuild on save.
3. Review the corresponding slide HTML and the [published article](../../article/index.html) after rebuilding.
4. Edit [slides.css](slides.css) for shared styling and [article.css](article.css) for article-only styles.
5. Edit the [article template](article-template.html) to change article navigation or page layout.
6. Keep [the generated article](../../article/index.html), [its stylesheet](../../article/article.css), and [its images](../../article/assets/) together when publishing or opening the article locally.

Run from the project root to rebuild on save, and press Ctrl+C to stop.

```powershell
node .claude/skills/rebuild-rca-slides/scripts/rebuild-slides.mjs --watch
```

## Editable files

1. [Обложка](00-cover.html)
2. [Резюме для архитектора](01-summary.html)
3. [Архитектурный контекст](02-architecture-context.html)
4. [Case Study: Шаг 1. Получаем топологию бизнес-функции](03-cartservice-topology.html)
5. [Case Study: Шаг 2. Обучаем модели и детектируем аномалии](04-cartservice-detection.html)
6. [Case Study: Шаг 3. Строим гипотезы](05-cartservice-story.html)
7. [Проверка Достоверности](06-validation.html)
8. [Что уже показано, а что ещё предстоит доказать](07-status.html)
9. [Анализ отраслевых решений](08-context.html)
10. [Типовая архитектура RCA](09-industry-architecture.html)
11. [Как ведём разработку и отладку RCA](10-development-workflow.html)
12. [Детектирование аномалий. Шаг 1 — классификация](11-anomaly-classification.html)
13. [Детектирование аномалий. Шаг 2 — обучение модели](12-anomaly-model-training.html)
14. [План развития с критериями приёмки](13-roadmap.html)

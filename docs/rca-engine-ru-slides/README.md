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
2. [Решаемая задача](01-problem.html)
3. [Резюме для архитектора](02-summary.html)
4. [Архитектурный контекст](03-architecture-context.html)
5. [Case Study: Шаг 1. Получаем топологию бизнес-функции](04-cartservice-topology.html)
6. [Case Study: Шаг 2. Обучаем модели и детектируем аномалии](05-cartservice-detection.html)
7. [Case Study: Шаг 3. Строим гипотезы](06-cartservice-story.html)
8. [Проверка Достоверности](07-validation.html)
9. [Что уже показано, а что ещё предстоит доказать](08-status.html)
10. [Анализ отраслевых решений](09-context.html)
11. [Типовая архитектура RCA](10-industry-architecture.html)
12. [Как ведём разработку и отладку RCA](11-development-workflow.html)
13. [Детектирование аномалий. Шаг 1 — классификация](12-anomaly-classification.html)
14. [Детектирование аномалий. Шаг 2 — обучение модели](13-anomaly-model-training.html)
15. [Модель данных](14-data-model.html)
16. [План развития](15-roadmap.html)

# RCA Engine slides

1. Open the [cover and contents](00-cover.html) in a browser.
2. Edit the Markdown file that matches each slide number.
   1. Add diagrams with a relative Markdown image path.
   2. Put source links under the project documents heading to render them as GitHub links.
   3. Ask Codex to rebuild the slide or start the command below to rebuild on save.
3. Review the corresponding HTML file after rebuilding.
4. Edit [slides.css](slides.css) for shared styling.
5. Open the [combined HTML presentation](../../index.html) to read all slides in one document.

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
9. [Решаемая проблема и отраслевой контекст](08-context.html)
10. [Модель данных: контекст важнее количества сигналов](09-contracts.html)
11. [Ключевое отличие: семантика рёбер вместо корреляции «всё со всем»](10-semantics.html)
12. [Алгоритм 3. Причинная атрибуция — дополнительная проверка, не магия](11-causal.html)
13. [Переход к realtime: управлять состоянием, а не пересчитывать мир](12-realtime.html)
14. [Open source first: писать только специфичную логику RCA](13-oss.html)
15. [Эксплуатационные компромиссы и путь к промышленному контуру](14-production.html)
16. [План развития с критериями приёмки](15-roadmap.html)

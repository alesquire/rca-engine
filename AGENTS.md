## Goal
Build an end-to-end solution for a realtime Root Cause Analysis (RCA) system inspired by Datadog Watchdog and Dynatrace Davis AI. Prefer OpenSource over new implementation.

## Project structure
* [table-of-contents.md](table-of-contents.md) — file/folder index. Read only when access to files is needed.
* [plan.md](plan/plan.md) — plan and execution rules. Follow them.
* [glossary.md](glossary.md) — terms and definitions. Add new terms here.
* [requirements.md](docs/requirements.md) - we should implement them.

## Document rules
* Architecture as Code: update all affected documents when making design changes. Keep them consistent.
* When improving a document — change existing text, do not append a new section.
* Statements and claims MUST include proof links.
* Prefer diagrams to text. Diagram descriptions should be short.
* Diagrams: PlantUML for class/data-model; PlantUML small/medium for architecture/flow/correlation, Mermaid for big. Mermaid for Gantt charts, xychart graphs. ASCII diagrams PROHIBITED.
* LaTeX for math formulas
* SVG/PNG only when explicitly requested. Do not parse pictures in source files.
* Save presentation diagrams as `*.drawio.png` with the editable Draw.io diagram embedded.
* Math: the simplest explanation when introducing a term. Short but precise. Don't simplify the task — simplify the explanation.
* English is used as an official documentation language, while some documents should be in Russian. New documents should be in English. Existing documents-continue using ocument language.

## Workflow rules
* Dialog mode: suggest change → user verifies → small iterations.
* Task is complete when the user says so. Tasks can be reopened.
* "check plan" / "verify plan" / "review plan" → invoke verify-plan skill immediately.
* Requests to regenerate the Russian RCA Engine presentation or one of its Markdown-backed slides → use [rebuild-rca-slides](.claude/skills/rebuild-rca-slides/SKILL.md).
* Complex research requiring subagents → propose a plan first. Max 2 subagents at a time without direct order.
* Be short and formal. Examples/explanations only when asked.
* Be economical with context. Read files only when essential.
* At 80% context limit → dump work to the target file and ask whether to continue. Max 30% of limit per task.
* Design for the target solution; PoC means less demanding implementation.
* never mark anything approved/signed-off without an explicit yes for that specific item.

## File management rules
* kebab-case for all file names.
* Keep [table-of-contents.md](table-of-contents.md) consistent — add new folders there.
* `git add` every new file immediately after creation.
* Automatic `git commit`, `git push` is PROHIBITED 
* No automatic file deletions. Move obsolete files to [obsolete](obsolete).
* [obsolete](obsolete) is archive-only — do not read, edit, or search unless explicitly asked.
* No code/code snippets unless explicitly requested.

## Code conventions
* Go contracts (data-model-contract/): no `json:"..."` tags; PK fields = `<EntityType>Id`, not `Id`.
* entity_id is a primary key, it is PROHIBITED to parse this key and extract data from the key
* Explicit types in Python. Inferred types are PROHIBITED

## Writing style
1. **One thesis per item.** Each numbered item is one assertion. One sentence. No paragraph.
2. **Numbered hierarchy carries structure.** Sub-points add detail or examples. Prose blocks are not used.
3. **No transitions.** No "Therefore", "Moreover", "In addition", "It is worth noting". The number is the link.
4. **No motivation prose.** State the rule. If the reason is needed, it is a one-line sub-point: `Reason: …`.
5. **No hedging.** Avoid "possibly", "in some cases", "we may", "it could be argued". State the rule; list exceptions as sub-points.
6. **Say it once.** No restatement, no summary at the end of a section.
7. **Show, don't narrate.** A table, a formula, or a diagram replaces prose whenever it can.
8. **Inline references only.** `[file.md §N]` or `[label](path)`. No footnotes, no parenthetical citations.
9. **One example, not three.** Examples appear only when the rule is otherwise ambiguous.
10. **Section length budget.** A section fits on one screen.
11. **Diagram captions ≤ 8 words.**
12. **Definition before use.** A term introduced in §K is used in §K+1 onward; never the other way.
13. **Minimal math.** A formula appears only when the algorithm will compute *exactly that* formula. No illustrative or schematic math.
    1. Forbidden: "score = f(x, y) ..." as a sketch.
    2. Allowed: the residual formula that the code actually evaluates.
14. **Diagrams over prose for correlation logic.** Any claim about how two metrics move together is shown as a plot (Mermaid `xychart-beta`) or a diagram, not described in words.
    1. Plot the two series. Annotate lag, lead, residual, overlap on the picture itself.
    2. A correlation rule without a plot is incomplete.

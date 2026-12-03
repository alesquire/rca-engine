# План развития с критериями приёмки

<div class="roadmap">

<article>

<span class="phase">Этап A</span>

### Укрепить достоверность прототипа

Зафиксировать ревизии, корпус и протокол; опубликовать per-case результаты и baseline. Формализовать directions, отрицательные корреляции и численные edge cases.

<p class="gate">Gate: воспроизводимый отчёт без скрытых fallback и ground-truth leakage.</p>

</article>

<article>

<span class="phase">Этап B</span>

### Ввести lifecycle и робастную severity

Интервалы OPEN/CLOSE, ACTIVE / COOLING / CLOSED, текущая масса из probe series, обработка MAD=0 и операционной значимости.

<p class="gate">Gate: lifecycle-сценарий проходит; существующие AC@1 / AC@3 не деградируют без объяснённого trade-off.</p>

</article>

<article>

<span class="phase">Этап C</span>

### Сделать повторный расчёт по дельтам

Persisted state, recalculate, deduplication, late arrivals, versioned verdict. Сначала корректность, затем warm start и точечные кэши.

<p class="gate">Gate: batch/replay equivalence, idempotency и recovery после перезапуска.</p>

</article>

<article>

<span class="phase">Этап D</span>

### Проверить переносимость и интеграцию

Внешний holdout, абляции, calibration knobs; адаптеры Kafka / metrics storage; нагрузочные тесты с реальными ограничениями.

<p class="gate">Gate: воспроизводимый выигрыш над baseline в заявленных сценариях и измеренный latency budget.</p>

</article>

<article>

<span class="phase">Этап E</span>

### Подключить causal-слой по готовности

Выбранный estimand, модели механизмов, валидность графа, drift checks; сравнение Graph и Graph+Causal без потери контекста.

<p class="gate">Gate: дополнительное качество оправдывает сложность, задержку и требования к истории.</p>

</article>

</div>

Этот порядок объединяет документированный локальный redesign с рекомендациями по доказательности и production-readiness. Он не является заявлением о выполненных задачах.

## Документы проекта

- [architecture-redesign-local.md, §3–4](../architecture/architecture-redesign-local.md)
- [requirements.md, constraints](../../requirements.md)
- [architecture.md, целевой causal-слой](../architecture/architecture.md)

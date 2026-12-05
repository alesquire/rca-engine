# Типовая архитектура RCA

![Типовая архитектура RCA: 10 блоков и 13 направленных связей](industry-rca-architecture.drawio.png)

**Блоки 1–4 — внешние.** RCA получает готовые метрики и топологию.

| Блок | Источник реализации | Почему выбран |
| --- | --- | --- |
| 1. Сбор телеметрии | [OpenTelemetry Collector](https://opentelemetry.io/docs/collector/) | Собирает и передаёт метрики, трассы и логи. |
| 2. Хранение телеметрии | [VictoriaMetrics](https://docs.victoriametrics.com/victoriametrics/) | Хранит ряды метрик и выдаёт данные за окно инцидента. |
| 3. Обнаружение топологии | [OpenTelemetry Service Graph Connector](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/main/connector/servicegraphconnector) | Выявляет зависимости сервисов по парам спанов. |
| 4. Хранение топологии | [ArangoDB](https://docs.arangodb.com/stable/graphs/) или [PostgreSQL + NetworkX](../architecture/architecture.md#7-tool-block-mapping) | Хранит сущности и связи для обхода графа. |
| 5. Обучение профиля | [statsmodels](../analysis/anomaly-detection/anomaly-detection.md#2-holt-winters) | Holt-Winters и SARIMA строят профиль по истории метрик. |
| 6. Детекция аномалий | [Пороговый детектор RCA](../../code/rca/engine/orchestrator/rca_orchestrator.py#L161) | Превращает превышение порога в событие аномалии. |
| 7. Корреляция аномалий | [Story Builder + NetworkX](../architecture/architecture.md#53-story-builder) | Группирует события по времени, топологии и бизнес-транзакции. |
| 8. Анализ первопричин | [NetworkX + NumPy](../../code/rca/engine/orchestrator/rca_orchestrator.py#L1200) | Personalized PageRank оценивает узлы графа инцидента. |
| 9. Оценка и ранжирование | [Модуль вердикта RCA](../../code/rca/engine/orchestrator/rca_orchestrator.py#L1287) | Формирует ранжированный список гипотез с оценками. |
| 10. Вывод и отчётность | [Verdict + PyYAML](../../code/rca/engine/dto/story.py) | Сохраняет вердикт и контекст инцидента в YAML. |

## Документы проекта

- [Исходная схема и полная матрица решений](../analysis/generic-rca-architecture.md)
- [Привязка инструментов к блокам архитектуры](../architecture/architecture.md#7-tool-block-mapping)

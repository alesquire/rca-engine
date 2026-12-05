# Модель данных

**Входные данные** — [топология, реестр метрик и временные ряды](../../code/rca/engine/orchestrator/rca_orchestrator.py#L130-L145).

**Результат работы** — [`Story`](../contracts/entity-contracts.md#story) (Инцидент) с обнаруженными аномалиями, подграфом инцидента и ранжированными кандидатами в первопричины.

![Связи сущностей в контракте RCA](rca-data-model.drawio.png)

1. [**Топология**](../contracts/entity-contracts.md#topology) — граф сервисов, операций и вызовов с деревьями шагов бизнес-транзакций.
2. [**Реестр метрик**](../contracts/entity-contracts.md#key-metric-registry-and-metricdefinition) — связывает метрику с сервисом или операцией и задаёт способ чтения ряда.
3. [**Временной ряд**](../contracts/entity-contracts.md#metrics-storage) — измеренные значения метрики с отметками времени.
4. [**Событие аномалии**](../contracts/entity-contracts.md#anomaly-event) — фиксирует открытие или закрытие аномалии, значение, прогноз и оценку отклонения.
5. [**Инцидент (`Story`)**](../contracts/entity-contracts.md#story) — объединяет события аномалий и хранит подграф затронутой топологии.
6. [**Вердикт**](../contracts/entity-contracts.md#verdict) — до трёх кандидатов в первопричины по убыванию `score`.
7. [**Диагностика**](../contracts/entity-contracts.md#troubleshooting) — отдельное поле `Story.troubleshooting` с промежуточными данными расчёта.

### Модель топологии

![Сервисы, операции, вызовы и шаги транзакций](rca-topology-model.drawio.png)

[Вызов и шаг транзакции](../contracts/entity-contracts.md#topology) могут ссылаться на `Service` напрямую, если у него нет операций. Для шага это конечная вершина дерева.

## Документы проекта

- [Контракт сущностей RCA](../contracts/entity-contracts.md)
- [Оркестратор прототипа](../../code/rca/engine/orchestrator/rca_orchestrator.py)
- [Исходная схема PlantUML](rca-data-model.puml)
- [Модель топологии в PlantUML](rca-topology-model.puml)

# Case Study: Шаг 2. Обучаем модели и детектируем аномалии

![Обучение на исторических рядах и три аномалии на топологии GetCart](cartservice-detection.drawio.png)

Итого мы видим три проблемы:
* Сервис заказов долго ждёт загрузки корзины
* Сервис корзин медленно отвечает
* В сервисе корзин повышенное потребление CPU

## Документы проекта

- [Алгоритмы детектирования аномалий](../analysis/anomaly-detection/anomaly-detection.md)
- [Holt-Winters](../analysis/anomaly-detection/holt-winters.md)
- [Формула оценки аномальности](../root-cause-analysis/rca-design.md#anomaly-event-payload)
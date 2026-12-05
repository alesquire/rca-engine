# Детектирование аномалий. Шаг 1 — классификация

**Метрики ведут себя по-разному.** Форма ряда определяет, нужна ли модель нормы и насколько чувствительно реагировать на отклонения.

![Пять форм рядов RPS: smooth, noizy, rare, flat-rate и stairs](../analysis/anomaly-detection/images/category-waveforms.png)

1. Собрали корпус типовых метрик RED и USE из [тестовых сценариев RCAEval](../analysis/rcaeval/operation-level-data.md#1-datasets-with-pre-extracted-operation-level-timeseries).
2. Просмотрели графики метрик и [вручную разметили пять классов](../../plan/step.1.27.timeseries-classification.md#step-description).
3. Извлекли признаки формы. Каждый ряд даёт набор характеристик:  [спектр Фурье](../analysis/anomaly-detection/categorization.md#32-how-the-fourier-spectrum-drives-the-decision) даёт периодичность, а автокорреляция, доля нулей и изменения уровня помогают различать сезонность, шум и ступени.
4. Обучили [многоклассовую логистическую регрессию](../../code/anomaly-detection/notebooks/pretrain.ipynb) на размеченных примерах, чтобы выбирать правило по классу нового ряда.
5. Проверили качество классификации на тестовом корпусе.

| Класс                                              | Форма ряда                            | Обучение модели                 | Детектирование аномалий                                 |
|----------------------------------------------------|---------------------------------------|---------------------------------|---------------------------------------------------------|
| [smooth](../../data/timeseries/rate/smooth/)       | Плавная сезонность, мало шума         | Holt–Winters                    | Допуск ±10% от прогноза. |
| [noizy](../../data/timeseries/rate/noizy/)         | Сезонность на фоне шума               | Holt–Winters                    | Допуск ±25% от прогноза. |
| [rare](../../data/timeseries/rate/rare/)           | Почти всегда ноль, редкие всплески    | Без обучения                    | Срабатывание выше фиксированного порога.                |
| [flat-rate](../../data/timeseries/rate/flat-rate/) | Почти постоянное ненулевое значение   | Единократное определение порога | Срабатывание ниже фиксированного порога.                |
| [stairs](../../data/timeseries/rate/stairs/)       | Постоянные участки со скачками уровня | Без обучения                    | Пропускаем. Уровни имеют случайный характер.            |

## Документы проекта

- [Размеченные ряды RPS](../../data/timeseries/rate/)
- [Графики пяти классов](../analysis/anomaly-detection/images/category-waveforms.png)
- [Периодограммы классов](../analysis/anomaly-detection/images/category-periodograms.png)
- [Методика классификации](../analysis/anomaly-detection/categorization.md)
- [Ноутбук классификации](../../code/anomaly-detection/notebooks/categorize.ipynb)

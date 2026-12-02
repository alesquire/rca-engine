# 🔍 RCA алгоритмы для микросервисов

Анализ корневых причин сбоев в микросервисных системах через призму **RED** и **USE** метрик.

---

## 📖 Оглавление

1. [Метрики микросервисов](#1-метрики-микросервисов)
2. [Метрические методы](#2-метрические-методы)
3. [Методы на основе графов](#3-методы-на-основе-графов)
4. [Мультимодальные методы](#4-мультимодальные-методы)
5. [Сравнение и выбор](#5-сравнение-и-выбор)
6. [📝 Глоссарий](#-глоссарий)
7. [🚀 Быстрый старт](#-быстрый-старт)
8. [📚 Ресурсы](#-ресурсы)

---

# 1. Метрики микросервисов

## 1.1 RED метрики (уровень сервиса)

**R**ate • **E**rrors • **D**uration

```mermaid
flowchart LR
    subgraph "Микросервис"
        direction TB
        A[Входящие запросы] --> B[Обработка]
        B --> C[Исходящие запросы]
    end
    
    R[Rate: запросов/сек] --> A
    E[Errors: % ошибок] --> B
    D[Duration: мс] --> B
    
    style R fill:#4CAF50,color:#fff
    style E fill:#f44336,color:#fff
    style D fill:#2196F3,color:#fff
```

| Метрика | Что измеряет | Пример |
|---------|-------------|--------|
| **Rate** | Количество запросов | `1000 req/s` |
| **Errors** | Процент ошибок | `5% 5xx ошибок` |
| **Duration** | Время ответа | `p99 = 250ms` |

## 1.2 USE метрики (уровень ресурсов)

**U**tilization • **S**aturation • **E**rrors

```plantuml
@startuml
title USE метрики для одного сервиса

package "payment-service" {
  [CPU Util: 85%] as cpu
  [Memory Sat: 92%] as mem
  [Disk IO: 45%] as disk
  [Network: 60%] as net
  [Error Rate: 2%] as err
}

cpu -down-> mem
mem -down-> disk
disk -down-> net
net -down-> err

note right of cpu
  **Utilization**
  % использования ресурса
end note

note right of mem
  **Saturation**
  % заполненности (очередь)
end note

note right of err
  **Errors**
  Аппаратные ошибки
end note
@enduml
```

| Метрика | Что измеряет | Критический порог |
|---------|-------------|-------------------|
| **Utilization** | % использования CPU/RAM | >80% |
| **Saturation** | % заполненности очереди | >90% |
| **Errors** | Ошибки диска/сети | >0% |

## 1.3 Пример: Online Boutique

```mermaid
flowchart TB
    subgraph "Frontend"
        FE[frontend]
    end
    
    subgraph "Backend Services"
        CS[cartservice]
        PS[productcatalogservice]
        OS[orderservice]
        ChS[checkoutservice]
        PayS[paymentservice]
    end
    
    subgraph "Data Stores"
        Redis[(redis)]
        DB[(database)]
    end
    
    FE --> CS
    FE --> PS
    FE --> OS
    OS --> ChS
    ChS --> PayS
    ChS --> CS
    CS --> Redis
    PS --> DB
    OS --> DB
    
    style FE fill:#4CAF50,color:#fff
    style PayS fill:#f44336,color:#fff
    style Redis fill:#FF9800,color:#fff
```

**Метрики для каждого сервиса:**

| Сервис | RED | USE |
|--------|-----|-----|
| `frontend` | latency, requests/s, errors | cpu, mem |
| `paymentservice` | latency, success_rate | cpu, mem, network |
| `cartservice` | latency, cart_ops/s | cpu, mem, redis_conn |
| `database` | query_latency, qps | cpu, mem, disk_io, connections |

---

# 2. Метрические методы

Анализируют **RED + USE** метрики без учёта графа зависимостей.

## 2.1 BARO (Bayesian Online Change Point Detection)

**📁 Файл:** `baro.py`

### 🎯 Идея

Найти сервис, где метрики **первыми** отклонились от нормы.

```mermaid
sequenceDiagram
    participant Time as Время
    participant frontend as frontend_latency
    participant paymentservice as paymentservice_latency
    
    rect rgb(230, 255, 230)
        Note over Time,paymentservice: Нормальная работа
        frontend-->>paymentservice: ~100ms
    end
    
    Note over Time: ⚡ Сбой в paymentservice
    
    rect rgb(255, 230, 230)
        frontend-->>paymentservice: 500ms!
        activate paymentservice
        Note over paymentservice: Change Point!
    end
```

### 📥 Вход

```python
# Метрики всех сервисов
columns = [
    "frontend_latency", "frontend_cpu",      # RED + USE
    "paymentservice_latency", "paymentservice_cpu",
    "cartservice_latency", "cartservice_mem",
    ...
]
```

### ⚙️ Алгоритм

```mermaid
graph TD
    A[Нормальный период] --> B[RobustScaler: median, IQR]
    B --> C[Аномальный период]
    C --> D[Z-score для каждой метрики]

    subgraph formula ["Формула"]
        D --> E["Z = (X - median) / IQR"]
    end

    E --> F["max(Z) по сервисам"]
    F --> G["Рейтинг: paymentservice -> cartservice -> ..."]

    style E fill:#fff3cd,stroke:#ffc107
```

**Формула:**

$$Z_{robust} = \frac{X - \text{median}}{\text{IQR}}$$

$$\text{score}_\text{сервиса} = \max(Z_\text{latency}, Z_\text{cpu}, Z_\text{mem}, ...)$$

### 📤 Выход

```python
{
    "ranks": [
        "paymentservice_cpu",      # 🔴 Причина найдена!
        "paymentservice_latency",
        "checkoutservice_latency",
        "cartservice_mem",
        ...
    ]
}
```

### 💡 Пример

```python
from RCAEval.e2e import baro

result = baro(data, inject_time=1692569339)
print(f"Корневая причина: {result['ranks'][0]}")
# 🔴 paymentservice_cpu
```

---

## 2.2 n-sigma (Z-score)

**📁 Файл:** `e2e/__init__.py`

### 🎯 Идея

**Правило 3-х сигм**: если метрика вышла за 3σ — это аномалия.

```mermaid
xychart-beta
    title "Нормальное распределение метрики"
    x-axis "Значение" [-3, -2, -1, 0, 1, 2, 3]
    y-axis "Плотность" 0 --> 0.4
    line [0.05, 0.12, 0.24, 0.4, 0.24, 0.12, 0.05]
    bar [0.02, 0.05, 0.14, 0.68, 0.14, 0.05, 0.02]
```

| Диапазон | % данных | Статус |
|----------|----------|--------|
| ±1σ | 68% | ✅ Норма |
| ±2σ | 95% | ⚠️ Внимание |
| ±3σ | 99.7% | 🔴 Аномалия |

### ⚙️ Алгоритм

$$Z = \frac{X - \mu}{\sigma}$$

$$\text{anomaly} = \begin{cases} \text{true}, & |Z| > 3 \\ \text{false}, & \text{иначе} \end{cases}$$

---

## 2.3 CIRCA (Contrastive RCA)

**📁 Файл:** `circa.py`

### 🎯 Идея

Построить **граф зависимостей** между метриками и найти источник распространения аномалии.

```mermaid
flowchart LR
    subgraph "Граф причинности"
        direction TB
        DB[(database)] --> OS
        OS --> ChS
        ChS --> PS
        PS --> FE
    end
    
    subgraph "Распространение сбоя"
        DB -.->|"CPU 100%"| OS
        OS -.->|"latency ↑"| ChS
        ChS -.->|"latency ↑"| PS
        PS -.->|"latency ↑"| FE
    end
    
    style DB fill:#f44336,color:#fff
    style OS fill:#ff9800
    style ChS fill:#ffcc80
    style PS fill:#ffe0b2
    style FE fill:#ffe0b2
```

### ⚙️ Алгоритм

```mermaid
flowchart TD
    A[Метрики] --> B[PC-алгоритм]
    B --> C["Граф: X → Y если corr(X,Y) > threshold"]
    C --> D[Random Hypothesis Testing]
    D --> E[Рейтинг узлов графа]
```

### 📤 Выход

```python
{
    "adj": [[0,1,0], [0,0,1], ...],  # Матрица смежности
    "ranks": ["database_cpu", "orderservice_latency", ...]
}
```

---

## 2.4 MicroCause

**📁 Файл:** `microcause.py`

### 🎯 Идея

Использовать **временные задержки**: если сервис A начал глючить **до** сервиса B, то A → B.

```mermaid
gantt
    title Временная линия сбоя
    dateFormat X
    axisFormat %H:%M:%S

    section database
        CPU spike :crit, db_cpu, 0, 10

    section orderservice
        Normal :done, ord_norm, after db_cpu, 5
        Latency ↑ :active, ord_lat, after ord_norm, 10

    section checkoutservice
        Normal :done, check_norm, after ord_lat, 5
        Latency ↑ :active, check_lat, after check_norm, 5

    section paymentservice
        Normal :done, pay_norm, after check_lat, 5
        Latency ↑ :active, pay_lat, after pay_norm, 5
```

### ⚙️ Алгоритм

**PCMCI** (PC-алгоритм с временными лагами):

$$X_t \perp Y_{t-\tau} | Z_{t-1}, ..., Z_{t-p}$$

Где $\tau$ — временная задержка влияния.

---

## 2.5 RUN (Robust Unsupervised Network)

**📁 Файл:** `run.py`

### 🎯 Идея

Нейросеть **предсказывает** нормальные значения метрик. Большая ошибка = аномалия.

```mermaid
flowchart LR
    A[Вход: метрики] --> B[Series Decomposition]
    B --> C[Trend]
    B --> D[Seasonality]
    C --> E[Linear Model]
    D --> E
    E --> F[Предсказание]
    F --> G{Ошибка}
    G -->|> threshold| H[🔴 Аномалия]
    G -->|< threshold| I[✅ Норма]
```

### 🧮 Формула

**Decomposition:**

$$X_t = T_t + S_t + R_t$$

**Предсказание:**

$$\hat{Y}_t = W_t \cdot T_t + b_t + W_s \cdot S_t + b_s$$

**Ошибка:**

$$\text{error} = |Y_\text{actual} - \hat{Y}_\text{predicted}|$$

---

## 2.6 MSCRED

**📁 Файл:** `mscred.py`

### 🎯 Идея

**ConvLSTM** сжимает метрики в latent space и восстанавливает. Плохая реконструкция = аномалия.

```mermaid
flowchart LR
    A[Матрица метрик<br/>сервисы × время] --> B[Convolution]
    B --> C[LSTM Encoder]
    C --> D[Latent Vector]
    D --> E[LSTM Decoder]
    E --> F[Реконструкция]
    F --> G{MSE ошибка}
    G -->|Высокая| H[🔴 paymentservice]
    G -->|Низкая| I[✅ frontend]
```

### 🧮 Формула

**ConvLSTM:**

$$\begin{aligned}
i_t &= \sigma(W_{xi} * X_t + W_{hi} * H_{t-1}) \\
f_t &= \sigma(W_{xf} * X_t + W_{hf} * H_{t-1}) \\
C_t &= f_t \circ C_{t-1} + i_t \circ \tanh(W_{xc} * X_t + W_{hc} * H_{t-1}) \\
H_t &= o_t \circ \tanh(C_t)
\end{aligned}$$

---

# 3. Методы на основе графов

Строят **граф вызовов** между сервисами и ищут источник в графе.

## 3.1 CausalRCA

**📁 Файл:** `causalrca.py`

### 🎯 Идея

Нейросеть учит **матрицу смежности** графа с ограничением **DAG** (нет циклов).

```mermaid
flowchart TD
    subgraph "Нейросеть"
        A[Метрики] --> B[MLP Encoder]
        B --> C[Adjacency Matrix A]
        C --> D[Mask: I - Aᵀ]
        D --> E[Latent Z]
        E --> F[MLP Decoder]
        F --> G[Реконструкция]
    end
    
    G --> H[Loss + DAG constraint]
    H --> B
    
    subgraph "DAG constraint"
        H --> I["h(A) = tr(e^(A∘A)) - d = 0"]
    end
```

### 🧮 Формула

**DAG ограничение** (чтобы не было циклов):

$$h(A) = \text{tr}(e^{A \circ A}) - d = 0$$

**Loss:**

$$\mathcal{L} = \underbrace{\|X - \hat{X}\|^2}_{\text{реконструкция}} + \lambda \cdot \underbrace{h(A)}_{\text{DAG}}$$

### 📤 Выход

```python
{
    "adj": [  # Граф зависимостей
        [0, 1, 0, 1],  # database → orderservice, checkoutservice
        [0, 0, 1, 0],  # orderservice → checkoutservice
        [0, 0, 0, 1],  # checkoutservice → paymentservice
        [0, 0, 0, 0]   # paymentservice (лист)
    ],
    "ranks": ["database_cpu", "orderservice_latency", ...]
}
```

---

## 3.2 PC PageRank

**📁 Файл:** `pc_pagerank.py`

### 🎯 Идея

1. **PC-алгоритм** строит граф причинности
2. **PageRank** находит наиболее "центральный" узел

```mermaid
flowchart LR
    subgraph "Граф сервисов"
        direction TB
        DB[(database)] --> OS
        OS --> ChS
        ChS --> PS
        ChS --> CS
    end
    
    subgraph "PageRank scores"
        DB -.->|"PR=0.35 🔴"| DB2[(database)]
        OS -.->|"PR=0.25"| OS2[orderservice]
        ChS -.->|"PR=0.20"| ChS2[checkoutservice]
        PS -.->|"PR=0.10"| PS2[paymentservice]
        CS -.->|"PR=0.10"| CS2[cartservice]
    end
```

### 🧮 Формула

**PageRank:**

$$PR(u) = \frac{1-d}{N} + d \sum_{v \in B_u} \frac{PR(v)}{L(v)}$$

Где:
- $d = 0.85$ — damping factor
- $B_u$ — сервисы, влияющие на $u$
- $L(v)$ — количество исходящих связей из $v$

---

## 3.3 Granger PageRank

**📁 Файл:** `granger_pagerank.py`

### 🎯 Идея

**Granger causality**: X влияет на Y, если прошлые значения X помогают предсказать Y.

```mermaid
flowchart LR
    subgraph "Временные ряды"
        A[database_cpu<br/>t-2, t-1, t] --> B[orderservice_latency<br/>t+1, t+2]
    end
    
    subgraph "Granger тест"
        B --> C{F-статистика}
        C -->|p < 0.05| D[✅ Влияние есть]
        C -->|p > 0.05| E[❌ Влияния нет]
    end
```

### 🧮 Формула

**Granger causality:**

$$Y_t = \alpha + \sum_{i=1}^{p} \beta_i Y_{t-i} + \sum_{j=1}^{q} \gamma_j X_{t-j} + \epsilon_t$$

$$H_0: \gamma_1 = \gamma_2 = ... = \gamma_q = 0$$

Если отвергаем $H_0$ → $X \to Y$.

---

# 4. Мультимодальные методы

Используют **метрики + логи + трассировки**.

## 4.1 TORAI

**📁 Файл:** `torai.py`

### 🎯 Идея

Объединить **3 источника** для более точной диагностики.

```mermaid
flowchart TB
    subgraph "Источники данных"
        M[Метрики<br/>CPU, latency]
        L[Логи<br/>error_rate, stack_trace]
        T[Трассировки<br/>span_duration, status_code]
    end
    
    M --> O[Объединение]
    L --> O
    T --> O
    
    O --> R[RCD анализ]
    R --> P[Рейтинг причин]
    
    style M fill:#4CAF50,color:#fff
    style L fill:#2196F3,color:#fff
    style T fill:#FF9800,color:#fff
    style P fill:#f44336,color:#fff
```

### 📥 Вход

```python
data = {
    "metric": pd.DataFrame({...}),      # RED + USE
    "logts": pd.DataFrame({...}),       # логи как time series
    "tracets_err": pd.DataFrame({...}), # ошибки трассировок
    "tracets_lat": pd.DataFrame({...})  # задержки трассировок
}
```

### 📊 Пример данных

**Метрики:**

| time | frontend_latency | paymentservice_cpu | ... |
|------|-----------------|-------------------|-----|
| 1000 | 120ms | 45% | ... |
| 1001 | 125ms | 48% | ... |

**Логи:**

| time | paymentservice_errors | cartservice_warnings |
|------|----------------------|---------------------|
| 1000 | 5 | 2 |
| 1001 | 12 | 3 |

**Трассировки:**

| time | checkoutservice_duration | paymentservice_status |
|------|-------------------------|----------------------|
| 1000 | 250ms | 200 |
| 1001 | 800ms | 500 |

---

## 4.2 TraceRCA

**📁 Файл:** `tracerca.py`

### 🎯 Идея

Анализ **трассировок запросов**: найти операции с аномальной длительностью.

```mermaid
sequenceDiagram
    participant User
    participant FE as frontend
    participant ChS as checkoutservice
    participant PS as paymentservice
    participant DB as database
    
    User->>FE: POST /checkout
    FE->>ChS: createOrder()
    ChS->>PS: chargeCard()
    
    rect rgb(255, 230, 230)
        PS->>DB: processPayment()
        Note over PS,DB: ⚠️ 2000ms (норма: 50ms)
    end
    
    DB-->>PS: OK
    PS-->>ChS: OK (503)
    ChS-->>FE: Error
    FE-->>User: 500
```

### ⚙️ Алгоритм

**1. Вычислить SLO для каждой операции:**

$$\text{mean}_{op} = \frac{1}{n} \sum \text{duration}$$

$$\text{std}_{op} = \sqrt{\frac{1}{n-1} \sum (\text{duration} - \text{mean}_{op})^2}$$

**2. Найти аномалии:**

$$\text{abnormal} = \begin{cases} \text{true}, & \text{duration} \geq \text{mean} + 3 \cdot \text{std} \\ \text{false}, & \text{иначе} \end{cases}$$

**3. Support & Confidence:**

$$\text{support}(op) = \frac{|\text{abnormal traces of } op|}{|\text{total abnormal traces}|}$$

$$\text{confidence}(op) = \frac{|\text{abnormal traces of } op|}{|\text{total traces of } op|}$$

**4. Jaccard Index для рейтинга:**

$$\text{ji}(op) = \frac{2 \cdot \text{support} \cdot \text{confidence}}{\text{support} + \text{confidence}}$$

### 📤 Выход

```python
{
    "ranks": [
        "paymentservice_processPayment",  # 🔴 support=0.8, confidence=0.9
        "checkoutservice_createOrder",     # support=0.5, confidence=0.6
        ...
    ]
}
```

---

## 4.3 CloudRanger

**📁 Файл:** `cloudranger.py`

### 🎯 Идея

PCMCI + ранжирование по центральности в графе вызовов.

```mermaid
flowchart TB
    subgraph "Трассировки"
        A[trace_id: abc123]
        B[span: frontend → checkoutservice]
        C[span: checkoutservice → paymentservice]
        D[span: paymentservice → database]
    end
    
    A --> B
    B --> C
    C --> D
    
    D --> E[PCMCI граф]
    E --> F[Centrality score]
    F --> G[Рейтинг сервисов]
```

---

# 5. Сравнение и выбор

## 5.1 Таблица сравнения

| Метод | RED | USE | Граф | Логи | Трассы | Скорость | Точность |
|-------|-----|-----|------|------|--------|----------|----------|
| **BARO** | ✅ | ✅ | ❌ | ❌ | ❌ | 🟢 Высокая | 🟡 Средняя |
| **n-sigma** | ✅ | ✅ | ❌ | ❌ | ❌ | 🟢 Очень высокая | 🔴 Низкая |
| **CIRCA** | ✅ | ✅ | ✅ | ❌ | ❌ | 🟡 Средняя | 🟢 Высокая |
| **CausalRCA** | ✅ | ✅ | ✅ | ❌ | ❌ | 🔴 Низкая | 🟢 Очень высокая |
| **PC PageRank** | ✅ | ✅ | ✅ | ❌ | ❌ | 🟡 Средняя | 🟢 Высокая |
| **TraceRCA** | ❌ | ❌ | ✅ | ❌ | ✅ | 🟢 Высокая | 🟢 Высокая |
| **TORAI** | ✅ | ✅ | ✅ | ✅ | ✅ | 🟡 Средняя | 🟢 Очень высокая |
| **MSCRED** | ✅ | ✅ | ❌ | ❌ | ❌ | 🔴 Низкая | 🟢 Высокая |
| **RUN** | ✅ | ✅ | ❌ | ❌ | ❌ | 🟡 Средняя | 🟢 Высокая |

## 5.2 Дерево выбора

```mermaid
flowchart TD
    A[Есть ли трассировки?] -->|Да| B[Есть ли логи?]
    A -->|Нет| C[Есть граф зависимостей?]
    
    B -->|Да| D[<b>TORAI</b><br/>Максимальная точность]
    B -->|Нет| E[<b>TraceRCA</b><br/>Только трассировки]
    
    C -->|Да| F[Нужна скорость?]
    C -->|Нет| G[<b>CIRCA</b><br/>Построит граф сам]
    
    F -->|Да| H[<b>BARO</b><br/>Быстро и просто]
    F -->|Нет| I[<b>CausalRCA</b><br/>Максимальная точность]
    
    style D fill:#4CAF50,color:#fff
    style H fill:#FFC107
    style I fill:#2196F3,color:#fff
```

## 5.3 Рекомендации

### 🟢 Сценарий 1: Только метрики (RED + USE)

```python
# Быстрая диагностика
from RCAEval.e2e import baro
result = baro(data, inject_time)

# Точная диагностика с графом
from RCAEval.e2e import causalrca
result = causalrca(data, inject_time)
```

### 🟡 Сценарий 2: Метрики + трассировки

```python
from RCAEval.e2e import tracerca
result = tracerca(traces_df, inject_time)
```

### 🔴 Сценарий 3: Полные данные (метрики + логи + трассы)

```python
from RCAEval.e2e import torai

data = {
    "metric": metrics_df,
    "logts": logs_df,
    "tracets_err": traces_err_df,
    "tracets_lat": traces_lat_df
}

result = torai(data, inject_time)
```

---

# 📝 Глоссарий

| Термин | Определение |
|--------|-------------|
| **RED** | Rate, Errors, Duration — метрики уровня сервиса |
| **USE** | Utilization, Saturation, Errors — метрики ресурсов |
| **SLI** | Service Level Indicator — индикатор качества |
| **SLO** | Service Level Objective — целевое качество |
| **DAG** | Directed Acyclic Graph — граф без циклов |
| **PCMCI** | PC-алгоритм с учётом временных лагов |
| **PageRank** | Алгоритм центральности узлов графа |
| **Granger** | Статистический тест причинности во времени |
| **Change Point** | Момент резкого изменения метрики |

---

# 🚀 Быстрый старт

```python
from RCAEval.e2e import baro, causalrca, tracerca, torai
from RCAEval.utility import read_data

# Загрузить данные
data = read_data("data.csv")
inject_time = 1692569339

# 1. Быстрая диагностика (BARO)
result = baro(data, inject_time)
print(f"🔴 {result['ranks'][0]}")

# 2. Точная диагностика (CausalRCA)
result = causalrca(data, inject_time)
print(f"Граф: {result['adj']}")
print(f"🔴 {result['ranks'][0]}")

# 3. С трассировками (TraceRCA)
traces = pd.read_csv("traces.csv")
result = tracerca(traces, inject_time)
print(f"🔴 {result['ranks'][0]}")
```

---

# 📚 Ресурсы

- [RCAEval GitHub](https://github.com/phamquiluan/RCAEval)
- [BARO статья (ACM FSE 2024)](https://dl.acm.org/doi/10.1145/3649846)
- [TORAI статья (FSE 2026)](https://doi.org/10.6084/m9.figshare.31925976)
- [Google SRE Book — Метрики](https://sre.google/sre-book/monitoring-distributed-systems/)

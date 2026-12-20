# Signal Desk

Учебный проект по жизненному циклу ML-моделей. Сервис маршрутизирует русскоязычные обращения клиентов финтех-приложения в одну из четырёх команд: карты, платежи, доступ, безопасность. Пользователь — оператор первой линии поддержки. Низкая уверенность (менее 0.55) означает ручную проверку.

## Почему я выбрал эту тему

Я работаю в Т-Банке и периодически разбираю кейсы BadCX, связанные с негативным клиентским опытом. При работе с данными поддержки сталкиваюсь с тем, что обращения не всегда корректно сопоставляются с категориями. Мне стало интересно, как машинное обучение может помочь с этой задачей. Поэтому для итогового проекта я выбрал маршрутизацию обращений. Хотел глубже разобраться в теме и пройти весь цикл работы с моделью на примере, который в будущем может пригодиться мне в работе.

## Данные и модель

Вариант В — компактная ML-модель scikit-learn, обучаемая на CPU. Данные полностью синтетические (80 обучающих обращений, 20 независимых проверочных случаев). Обучающие примеры создавались вручную по четырём категориям. Eval содержит 16 валидных текстов и 4 проверки неверного формата. Реальные обращения и персональные данные отсутствуют.

## Архитектура

```mermaid
flowchart LR
  D[train.csv + eval v1] --> P[prepare]
  P --> E[evaluate]
  E --> M[(MLflow)]
  E --> V[validate]
  V -->|pass| R[publish / Registry]
  V -->|fail| B[stop]
  R --> A[FastAPI + web demo]
  A --> L[JSON logs]
  L --> H[monitor and rollback]
```

Baseline — TF-IDF слов + логистическая регрессия. Candidate — TF-IDF слов и символьных n-грамм + логистическая регрессия, чтобы учитывать словообразование и опечатки. Degraded — обученный DummyClassifier, контролируемая симуляция регрессии. Все версии проверяются на одном наборе. Порог принят до финальных запусков и записан в `eval/policy.json`: accuracy ≥ 0.75 и 100% отказов на некорректном вводе. При 16 валидных примерах это минимум 12 верных. Оценка учебная и не подтверждает промышленную пригодность.

## Установка

Репозиторий публичный: [kimlesa/signal-desk](https://github.com/kimlesa/signal-desk). Для первого запуска выполните:

```bash
git clone https://github.com/kimlesa/signal-desk.git
cd signal-desk
```

Чтобы сразу запустить веб-интерфейс с обученной моделью, достаточно Git и Docker Desktop (см. [Docker](#docker)). Для полного жизненного цикла в локальном Python установите Python 3.11, например через [uv](https://docs.astral.sh/uv/). Окружения `.runtime` и `.airflow-venv`, база MLflow и файлы моделей создаются при запуске.

Python 3.11, Git; для контейнера Docker Desktop. GPU, API-ключ и облако не нужны. На Mac с Apple Silicon достаточно CPU и нескольких гигабайт свободного места. Команды выполнять из корня проекта.

```bash
python3.11 --version
python3.11 -m venv .runtime
source .runtime/bin/activate
pip install -r requirements.txt
python -m pytest -q
```

Если установка в доверенной корпоративной сети завершается ошибкой `CERTIFICATE_VERIFY_FAILED`, экспортируйте путь к PEM-файлу доверенных корневых сертификатов этой сети (`export PIP_CERT=/path/to/trusted-ca.pem`) и повторите `pip install`. Эта настройка применяется и к отдельному окружению Airflow. Проверку TLS отключать не требуется.

## Эксперименты и выпуск

| Версия | Accuracy | Macro F1 | Gate |
|---|---:|---:|---|
| baseline-v1 | 93.75% | 0.9365 | pass |
| candidate-v2 | 100% | 1.0000 | pass |
| degraded-v3 | 25% | 0.1000 | blocked |

Фактические отчёты находятся в `artifacts/`; ID запусков и зарегистрированных версий указаны в паспорте. Для повторной оценки после изменений в репозитории используйте новый run-key.

```bash
python -m pipeline run --variant baseline --run-key baseline-v1
python -m pipeline run --variant candidate --run-key candidate-v2
# Должна завершиться с кодом 1 после validate
python -m pipeline run --variant degraded --run-key degraded-v3
```

По умолчанию локальные результаты в `.state/runs/<run-key>`, модели в `.state/releases/<run-key>`, активная версия в `.state/active.json`. Каждый запуск сохраняет снимок данных и eval, хеши, commit/архив исходников, версии зависимостей, параметры, матрицу ошибок и ID эксперимента. SQLite хранит MLflow и Registry. Повтор с тем же ключом и идентичными входами переиспользует результаты; при изменении исходников, данных или окружения требуется новый ключ. Публикация вызывает gate повторно и не регистрирует заблокированную модель.

Интерфейс MLflow (отдельный терминал):

```bash
source .runtime/bin/activate
mlflow ui --backend-store-uri "sqlite:///$(pwd)/.state/mlflow.db" --host 127.0.0.1 --port 5000
```

Открыть http://127.0.0.1:5000, эксперимент `signal-desk-routing` и модель `signal-desk-router`. Документация: [MLflow Registry](https://mlflow.org/docs/latest/ml/model-registry/tutorial/).

## Airflow

Отдельное окружение предотвращает конфликт зависимостей. Используется официальный файл constraints Airflow 2.10.5 для Python 3.11.

```bash
python3.11 -m venv .airflow-venv
.airflow-venv/bin/pip install "apache-airflow==2.10.5" --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-2.10.5/constraints-3.11.txt"
export AIRFLOW_HOME="$PWD/.airflow"
export AIRFLOW__CORE__DAGS_FOLDER="$PWD/dags"
export AIRFLOW__CORE__LOAD_EXAMPLES=False
export SIGNAL_PROJECT_ROOT="$PWD"
export SIGNAL_PYTHON="$PWD/.runtime/bin/python"
.airflow-venv/bin/airflow db migrate
.airflow-venv/bin/airflow dags test signal_desk_release 2025-01-02T00:00:00+00:00 --conf '{"variant":"candidate"}'
.airflow-venv/bin/airflow dags test signal_desk_release 2025-01-03T00:00:00+00:00 --conf '{"variant":"degraded"}'
```

Для автоматической проверки success → blocked → repeat в одном процессе используйте отдельное тестовое состояние:

```bash
export AIRFLOW_HOME="$PWD/.airflow/check"
export SIGNAL_STATE="$PWD/.state/airflow-check"
.airflow-venv/bin/airflow db migrate
.airflow-venv/bin/python -m scripts.check_airflow
unset SIGNAL_STATE
export AIRFLOW_HOME="$PWD/.airflow"
```

Эта проверка выполнена в локальном Docker-окружении с Airflow 2.10.5, результат записан в `artifacts/airflow-container-check.log`. Отдельный нативный DAG test на Mac также завершился успешно. В первом контейнерном тесте повтор вызвал ошибку внешнего ключа FAB (ab_user). В скрипте проверки явно загружены модели FAB, повтор затем прошёл успешно.

DAG `signal_desk_release` имеет последовательность prepare → evaluate → validate → publish. При неуспешной проверке publish не выполняется. Для UI можно запустить `.airflow-venv/bin/airflow standalone` и открыть http://localhost:8080 (учётные данные появятся в консоли). См. [официальный Quick Start](https://airflow.apache.org/docs/apache-airflow/2.10.5/start.html).

## Сервис и демо

```bash
source .runtime/bin/activate
SIGNAL_LOG="$PWD/.state/requests.jsonl" uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- http://127.0.0.1:8000 — интерактивное демо.
- http://127.0.0.1:8000/docs — документация OpenAPI.

```bash
curl -s http://127.0.0.1:8000/health
curl -s http://127.0.0.1:8000/version
curl -s -X POST http://127.0.0.1:8000/predict -H 'Content-Type: application/json' -d '{"text":"Перевод завис и не зачисляется"}'
curl -s -X POST http://127.0.0.1:8000/predict -H 'Content-Type: application/json' -d '{"text":" "}'
```

Ответ POST содержит category, confidence, manual_review, version, request_id. Невалидный запрос возвращает 422 без inference. Настройки описаны в `.env.example` (переменные экспортируются shell, например `set -a; source .env; set +a`).

## Docker

Установлен Docker Desktop 4.103.0 (Docker Engine 29.10.2). Если утилита Docker не найдена в новом терминале Mac, выполните `export PATH="$HOME/.docker/bin:$PATH"`.

```bash
docker build -t signal-desk:1.0 .
docker run --rm -p 8000:8000 --name signal-desk signal-desk:1.0
```

Сборка обучает и публикует baseline и candidate, затем переносит только выпущенные модели в runtime-образ. Образ использует Python 3.11.14-slim-bookworm. На сетях с дополнительным доверенным CA можно передать PEM-файл в BuildKit без помещения сертификата в слой образа: `docker build --secret id=pip_ca,src=/path/to/trusted-ca.pem -t signal-desk:1.0 .`. На данном Mac такая сборка прошла проверку TLS с системными сертификатами. Повторить curl-запросы выше. Фактически контейнер проверен на 127.0.0.1:8001, чтобы локальный сервис на 8000 продолжал работать. Для отката Docker: остановить контейнер, запустить `docker run --rm -p 8000:8000 -e SIGNAL_RELEASE=baseline-v1 signal-desk:1.0` и проверить /version и /predict. Для локального сервиса остановить текущий процесс, выполнить `python -m pipeline rollback --run-key baseline-v1`, повторить запуск и smoke-test. Возврат кандидата аналогично через его ID.

### Локальный стенд MLflow, Airflow и API в Docker

Для одновременного запуска трёх компонентов в Docker подготовить образы:

```bash
docker build -t signal-desk:1.0 .
docker build --target build -t signal-desk:training .
curl -fsSL https://raw.githubusercontent.com/apache/airflow/constraints-2.10.5/constraints-3.11.txt -o /tmp/signal-airflow-constraints.txt
docker build -f scripts/Dockerfile.airflow-ui \
  --secret id=airflow_constraints,src=/tmp/signal-airflow-constraints.txt \
  -t signal-desk:airflow-ui .
bash scripts/start_walkthrough.sh
```

MLflow доступен на http://127.0.0.1:5001, Airflow на http://127.0.0.1:8085. При первом запуске дождитесь готовности Airflow, войдите как `admin` с паролем из локального файла `.airflow/standalone_admin_password.txt` и запустите DAG `signal_desk_release` с вариантом `candidate`. То же можно выполнить из терминала:

```bash
docker exec signal-desk-airflow-ui airflow dags unpause signal_desk_release
docker exec signal-desk-airflow-ui airflow dags trigger signal_desk_release --conf '{"variant":"candidate"}'
```

Когда в Airflow запуск получит статус success, повторите `bash scripts/start_walkthrough.sh`, чтобы запустить API на http://127.0.0.1:8002. Для загрузки нового опубликованного релиза выполните `docker restart signal-desk-live`.

## CI, логи и эксплуатация

После выпуска baseline-v1 и candidate-v2 можно получить свидетельства запросов, мониторинга и отката командой `python -m scripts.demo_evidence`.

GitHub Actions определён в `.github/workflows/ci.yml`: тесты, выпуск допустимой версии, проверка блокировки деградировавшей модели, сохранение отчётов. Тот же сценарий успешно проверен в чистом локальном Git-клоне внутри Docker; см. `artifacts/clean-clone-ci.log`. Удалённые запуски доступны во вкладке [Actions](https://github.com/kimlesa/signal-desk/actions).

Результаты финальной проверки на двух независимых чистых клонах, включая сборку Docker, Airflow, MLflow Registry, запуск API и откат, собраны в [artifacts/fresh-clone-check.md](artifacts/fresh-clone-check.md).

Первый [успешный запуск GitHub Actions](https://github.com/kimlesa/signal-desk/actions/runs/50634090622) содержит артефакт `quality-reports`. Сведения о более позднем выпуске для стенда защиты (Registry version 4) и блокировке деградировавшей модели сохранены в `artifacts/airflow-defense-success/` и `artifacts/airflow-defense-blocked/`.

JSON-логи запросов содержат request_id, latency_ms, status, version, размер текста, категорию и manual_review. Тексты и исходные тела запросов не записываются. Размер ввода ограничен 500 символами. Для учебного сервиса ожидаем p95 latency < 100 мс, долю HTTP 5xx < 1%; при изменении этих показателей смотрим логи по версии, проверяем smoke-test и откатываемся при подтверждённой регрессии. Качество контролируем по ручной разметке выборки заявок оператором, accuracy < 0.75 — остановка автоматической маршрутизации и проверка версии. В продакшене отдельно оцениваются классы с высокими рисками, качество на реальном потоке, drift, права доступа, ограничение HTTP body на ingress.

Инструменты локальные и бесплатные. Стоимость подписки 0; используются CPU, RAM и диск. Уверенность модели — оценка вероятности класса, она не калибрована. Короткие, двусмысленные, смешанные обращения могут ошибочно маршрутизироваться, поэтому оператор подтверждает рискованные заявки вручную.

При проверке живой сервис занимал около 78 MiB RAM в покое. Для будущей оценки качества оператор может записывать итоговую проверенную категорию и `request_id` в отдельную таблицу обратной связи, затем сопоставлять их с категорией и версией из JSON-логов. Для учебной проверки используются только синтетические обращения; реальные тексты и персональные данные в репозиторий не добавляются.

При занятом порте — завершить предыдущий процесс или использовать другой порт. При ошибке запуска API — проверить активный релиз и повторить pipeline. При ошибке gate — открыть evaluation.json и validation.json. При проблеме импорта Airflow убедиться, что заданы независимые окружения и путь к runtime Python. Для сдачи см. `project_passport.md` и `artifacts/`.

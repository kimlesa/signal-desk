# Signal Desk: сценарий защиты

Продолжительность — 7–10 минут. На этом Mac уже подготовлены локальные образы, эксперименты, Registry, Airflow и данные. GPU и платные API не нужны.

## Setup — подготовка перед показом

1. Открыть Docker Desktop и дождаться запуска Engine.
2. В терминале перейти в корень проекта и выполнить:

   ```bash
   cd "/Users/i.s.shin/Documents/ChatGPT/учеба/signal-desk"
   bash scripts/start_walkthrough.sh
   ```

3. Открыть [Airflow](http://127.0.0.1:8085/home), [MLflow](http://127.0.0.1:5001/#/experiments/1) и [живой веб-сервис](http://127.0.0.1:8002/). При необходимости входа в Airflow логин `admin`; пароль можно прочитать в локальном файле `.airflow/standalone_admin_password.txt`. Не показывать пароль на защите.

Проверить сервисы заранее: `curl -fsS http://127.0.0.1:8002/health`. После публикации нового релиза перезапустить контейнер: `docker restart signal-desk-live`. При отсутствии команды docker добавить `export PATH="$HOME/.docker/bin:$PATH"`.

Если образы были удалены, собрать их снова. В обычной сети:

```bash
docker build -t signal-desk:1.0 .
docker build --target build -t signal-desk:training .
curl -fsSL https://raw.githubusercontent.com/apache/airflow/constraints-2.10.5/constraints-3.11.txt -o /tmp/signal-airflow-constraints.txt
docker build -f scripts/Dockerfile.airflow-ui \
  --secret id=airflow_constraints,src=/tmp/signal-airflow-constraints.txt \
  -t signal-desk:airflow-ui .
```

Если сеть требует дополнительный доверенный CA, для каждой сборки можно добавить `--secret id=pip_ca,src=/path/to/trusted-ca.pem` (см. README). Docker Desktop, Airflow и MLflow используют локальные порты; 8085 выбран, потому что порт 8080 уже занят другим сервисом.

## 1. Задача и данные (1 минута)

Открыть `data/train.csv`, `eval/cases.jsonl`, `eval/policy.json`.

Сказать: «Я решаю задачу классификации обращений в первую линию финтех-поддержки. Обучение идёт на 80 синтетических текстах, 20 отдельных случаев проверяют качество и валидацию ввода. Baseline использует словные TF-IDF признаки, candidate дополнительно использует символьные n-граммы. Порог выпуска — accuracy не менее 0.75 и 100% отклонённых невалидных запросов».

## 2. MLflow (1–2 минуты)

Открыть [Experiments → signal-desk-routing](http://127.0.0.1:5001/#/experiments/1). На вкладке Runs сравнить baseline-v1, candidate-v2 и degraded-v3. Через Columns можно включить accuracy, macro_f1, invalid_rejection и tag quality_gate. Число 1 соответствует 100%, 0.9375 — 93.75%, 0.25 — 25%.

Открыть [candidate-v2](http://127.0.0.1:5001/#/experiments/1/runs/30e9b6fac0a5445a88e5da9c59f5bf94):

- Overview → Details: Run ID, время, git_commit, train_sha256, eval_sha256, quality_gate.
- Parameters: variant=candidate, seed=42, train_rows=80, параметры TF-IDF и LogisticRegression.
- Metrics: accuracy=1, macro_f1=1, invalid_rejection=1. Метрики получены на 16 классификационных и 4 невалидных случаях.
- Artifacts → evaluation.json: матрица ошибок и ожидаемые/фактические ответы по каждому случаю. manifest.json связывает код, данные и зависимости; validation.json содержит решение gate; inputs содержит снимок CSV и eval; model — обученную модель и окружение.
- Models → signal-desk-router: Registry, версии выпущенных моделей, ссылка Source Run позволяет восстановить происхождение.

У degraded-v3 есть артефакт в experiment tracking, но нет версии в Registry, потому что quality_gate=blocked. MLflow Run ID — идентификатор эксперимента; Registry Version — порядковый номер зарегистрированного выпуска.

## 3. Airflow: запуск обучения из интерфейса (2 минуты)

Открыть [DAG signal_desk_release](http://127.0.0.1:8085/dags/signal_desk_release/grid?tab=graph). Показать граф с четырьмя задачами и Schedule: None. DAG запускается вручную.

1. Включить переключатель Pause/Unpause, если DAG на паузе.
2. Нажать ▶ Trigger DAG.
3. В поле variant ввести `candidate`.
4. Нажать Trigger. В Grid или Graph наблюдать состояния задач.
5. Нажать evaluate → Logs. Найти строку `evaluate: accuracy=1.000; run=...`.
6. Нажать validate → Logs: passed=True. Publish → Logs: номер новой версии Registry.

Объяснить: prepare сохраняет снимок и хеши входов; evaluate реально вызывает fit и оценивает модель; validate применяет пороги; publish регистрирует артефакт и меняет указатель active.json. Результаты пишутся в ту же MLflow SQLite базу.

Свежий успешный демонстрационный запуск: [Graph](http://127.0.0.1:8085/dags/signal_desk_release/grid?dag_run_id=manual__2026-12-20T13%3A18%3A25%2B00%3A00&tab=graph). [MLflow Run](http://127.0.0.1:5001/#/experiments/1/runs/1ffb41de87714b058d0ae6220f01384c). [Registry version 4](http://127.0.0.1:5001/#/models/signal-desk-router/versions/4).

На защите лучше показывать свежие ручные запуски. Первый DAG test использовал историческую логическую дату 2025-01-02, поэтому его длительность в Grid отражается с большим интервалом до текущей даты.

## 4. Airflow: блокировка плохой версии (1 минута)

Повторить Trigger DAG с `variant=degraded`. Evaluate завершится зелёным и запишет accuracy 0.25. Validate после одной автоматической повторной попытки будет красным, а publish получит upstream_failed. В Logs шага validate показать `Quality gate blocked the release` и `accuracy: False`.

[Граф заблокированного запуска](http://127.0.0.1:8085/dags/signal_desk_release/grid?dag_run_id=manual__2026-12-20T13%3A18%3A46%2B00%3A00&tab=graph), [логи gate](http://127.0.0.1:8085/dags/signal_desk_release/grid?dag_run_id=manual__2026-12-20T13%3A18%3A46%2B00%3A00&tab=logs&task_id=validate), [MLflow run с accuracy 0.25](http://127.0.0.1:5001/#/experiments/1/runs/09adba2f493d43b1b756145ce338cd79).

## 5. Выпуск и inference (1 минута)

После успешного запуска:

```bash
docker restart signal-desk-live
curl --retry 5 --retry-connrefused -fsS http://127.0.0.1:8002/version
```

Открыть [веб-сервис](http://127.0.0.1:8002/) и ввести «Банкомат не отдал наличные» или «Перевод завис и не зачисляется». Нажать «Определить маршрут». Обратить внимание на версию модели, категорию, уверенность, request_id и задержку. В [метаданных версии](http://127.0.0.1:8002/version) сверить mlflow_run_id, registry_version и accuracy с MLflow.

Живой сервис монтирует папку релизов `.state` на чтение. Он загружает текущий active.json при старте; новый publish требует рестарта сервиса для загрузки новой модели. Оригинальный образ на порту 8001 содержит собранный ранее candidate-v2.

## 6. Откат и тесты (1 минута)

Запомнить действующий `version` из /version (в демонстрации — `airflow-2b4eb2f69177507d`). Далее:

```bash
docker exec signal-desk-airflow-ui /usr/local/bin/python -m pipeline rollback --run-key baseline-v1
docker restart signal-desk-live
curl --retry 5 --retry-connrefused -fsS http://127.0.0.1:8002/version
```

Версия API должна стать baseline-v1, Registry version 1. Вернуть выбранный выпуск (подставить актуальное значение version):

```bash
docker exec signal-desk-airflow-ui /usr/local/bin/python -m pipeline rollback --run-key airflow-2b4eb2f69177507d
docker restart signal-desk-live
curl --retry 5 --retry-connrefused -fsS http://127.0.0.1:8002/version
```

Для показа автоматических тестов:

```bash
docker exec signal-desk-airflow-ui /usr/local/bin/python -m pytest -q -p no:cacheprovider
```

Ожидаемый итог — 8 passed. Отдельно открыть `.github/workflows/ci.yml`; сценарий CI уже проверен локально в чистом Git-клоне.

## Ручной CLI без Airflow

Тот же pipeline доступен из терминала. Для нового ключа:

```bash
run_key="manual-$(date +%Y%m%d-%H%M%S)"
docker exec signal-desk-airflow-ui /usr/local/bin/python -m pipeline prepare --variant candidate --run-key "$run_key"
docker exec signal-desk-airflow-ui /usr/local/bin/python -m pipeline evaluate --run-key "$run_key"
docker exec signal-desk-airflow-ui /usr/local/bin/python -m pipeline validate --run-key "$run_key"
docker exec signal-desk-airflow-ui /usr/local/bin/python -m pipeline publish --run-key "$run_key"
```

Для быстрого полного запуска одной командой: `docker exec signal-desk-airflow-ui /usr/local/bin/python -m pipeline run --variant candidate`. Использовать новые ключи для новых экспериментов.

## Что сказать при вопросах преподавателя

- 100% — метрика на маленьком учебном eval. На реальных данных потребуется отдельная, более широкая проверка.
- Airflow с SQLite и SequentialExecutor используется для локальной учебной демонстрации. Для параллельной эксплуатации потребуются другой metadata backend и executor.
- Контейнерные запуски маркируются source-archive, поскольку в образе отсутствует Git executable; manifest сохраняет хеши исходников и входов. Нативные исходные эксперименты сохраняют Git commit.
- MLflow предупредил о невозможности автоматически вывести сигнатуру sklearn-модели из input example; зарегистрированный sklearn-артефакт проверен реальным inference, вход и выход строго определены FastAPI.

# Паспорт Signal Desk

**Версия проекта** 1.0.0. Вариант В, локальная ML-модель для маршрутизации обращений оператором первой линии. Четыре класса: карты, платежи, доступ, безопасность.

## Происхождение

- GitHub-репозиторий: [https://github.com/kimlesa/signal-desk](https://github.com/kimlesa/signal-desk) (приватный).
- Python 3.11.14, scikit-learn 1.6.1, NumPy 1.26.4, MLflow 2.22.1, Airflow 2.10.5, FastAPI 0.115.12.
- Данные `data/train.csv` (80 вручную составленных синтетических примеров). Набор `eval/cases.jsonl`, версия 1.0.0, 16 валидных + 4 невалидных случаев. Хеши входят в manifest каждого запуска. Seed 42.
- Baseline TF-IDF слов + LogisticRegression(C=8.0, max_iter=500). Candidate добавляет символьные n-граммы длиной 2–5 и биграммы слов. Degraded — DummyClassifier.
- Главная метрика accuracy ≥ 0.75 на валидном вводе; дополнительное условие — 100% отклонений невалидного. Macro F1 и confusion matrix сохраняются.

## Эксперименты

Финальная локальная оценка на фиксированном eval дала следующие результаты.

| Версия | Accuracy | Macro F1 | Верных валидных |
|---|---:|---:|---:|
| baseline | 0.9375 | 0.9365 | 15/16 |
| candidate | 1.0000 | 1.0000 | 16/16 |
| degraded | 0.2500 | 0.1000 | 4/16 |

Случай 08 «Что делать с неудачным платижом»: baseline выбрал fraud вместо payments (слово с опечаткой не совпало со словарём). Candidate использует фрагменты слова и предсказывает payments. Случай 14 «Чужая покупка, я её не совершал»: деградировавшая модель ошибочно выбрала access вместо fraud, так как предсказывает только наиболее частый класс. Этот риск ловит quality gate. Candidate дал правильный ответ на все 16 примеров; размер eval мал и оценка не переносится автоматически на боевые данные.

Команды и порог приведены в README. MLflow experiment `signal-desk-routing`, Registry `signal-desk-router`. Версия выпуска связана с run ID, хешем данных и модели в `release.json`.

Эксперимент ID 1; исходный commit `3005022ce942e52c19aa71dd30445cf4d6560cd2`.

| ID выпуска | MLflow run ID | Registry version | Gate |
|---|---|---:|---|
| baseline-v1 | b17266f1870b4d2cbae6ba6cd3c66bff | 1 | pass |
| candidate-v2 | 30e9b6fac0a5445a88e5da9c59f5bf94 | 2 | pass |
| degraded-v3 | 33b777a070e94b99bd419546777efa50 | — | blocked |

Выбран candidate-v2. SHA-256 eval `efead4c9e8e03c312e996ebbfd0d8722690bcde33b5c88deab36bc7dd10043a8`. SHA-256 модели `2de1cabc2be7ed75b1c65257072a58ab9b9d1675487c9721ce0f384397701681`. Все 4 невалидных запроса отклонены каждой версией. Отчёты и метаданные сохранены в `artifacts/baseline-v1/`, `artifacts/candidate-v2/`, `artifacts/degraded-v3/`. MLflow предупредил о невозможности автоматического вывода сигнатуры из текстового input example; модель сохранена в sklearn flavor и зарегистрирована. API имеет собственную строгую схему ввода/вывода. Версия 2 загружена непосредственно из Registry через mlflow.sklearn.load_model; реальный прогноз payments подтвердил работоспособность сохранённого sklearn-артефакта (artifacts/registry-load.log).

## Pipeline и сервис

DAG `signal_desk_release` выполняет prepare → evaluate → validate → publish. Запуск с degraded должен завершиться блокировкой на validate. Повтор с неизменными входами переиспользует артефакты. Фактический запуск на Mac `manual__2025-01-02T00:00:00+00:00` завершился success на всех четырёх шагах и зарегистрировал версию 3. Лог в `artifacts/airflow-success.log`, отчёт в `artifacts/airflow-native/`. В отдельном локальном Docker-окружении тот же DAG прошёл success для candidate, failed для degraded (validate сделала две попытки, publish не выполнен), затем повтор candidate переиспользовал идентичный выпуск и артефакты. Подтверждения `artifacts/airflow-container-first.log`, `artifacts/airflow-container-check.log`, `artifacts/airflow-container-success/` и `artifacts/airflow-container-blocked/`. Проверка воспроизводится скриптом `scripts/check_airflow.py`.

API: GET /health, GET /version, POST /predict. Образ `signal-desk:1.0` успешно собран (Docker Desktop 4.103.0, Engine 29.10.2, linux/arm64). ID образа `sha256:367ec2dde204065a6fbd71713b4941859b36b3ee353b7de7ef681092e6c2aabe`, размер 603 MB. Контейнер прошёл /health, /version и POST /predict (payments, confidence 0.9324). Подготовка модели повторена внутри образа, поэтому у Docker выпуска отдельный run ID и модельный хеш при том же eval. Проверён также запуск того же образа с SIGNAL_RELEASE=baseline-v1 (успешный health и predict); после временного сброса HTTP-соединения candidate прошёл повторный smoke-test. См. `artifacts/docker-build.log`, `artifacts/docker-smoke.log`. GitHub Actions запускает pytest и quality gate. Локально выполнены 8 тестов (8 passed, 1 предупреждение о deprecated alias TestClient). Та же последовательность тестов и quality gate успешно проверена в чистом Git-клоне в локальном Linux-контейнере (artifacts/clean-clone-ci.log, CLEAN_CLONE_CI_PASS). Конфигурация GitHub Actions и история запусков доступны в [Actions](https://github.com/kimlesa/signal-desk/actions).

## Мониторинг и откат

Фактическая проверка FastAPI через TestClient на опубликованных моделях: candidate-v2 → baseline-v1 → candidate-v2. 9 запросов, медиана 2.078 мс, p95 5.881 мс, 3 ожидаемых ответа 422, 0 ошибок 5xx. См. `artifacts/smoke_rollback.json`, `artifacts/requests.jsonl`, `artifacts/monitoring.json`. Измерения относятся к локальному процессу на Apple Silicon с 16 ГБ RAM; сетевые задержки в них не учитываются.

Логи содержат request_id, latency_ms, HTTP status, версию, длину текста и безопасный метаданный результат. Логи не содержат ввод клиента. При accuracy < 0.75 по ручной разметке, p95 > 100 мс либо ошибках 5xx > 1% проверяется последняя версия. Для отката — переключить active.json командой pipeline rollback, перезапустить API, проверить /version, /health и POST /predict. В Docker допускается переключение SIGNAL_RELEASE и перезапуск контейнера.

Локальные CPU, подписка 0. Учебная модель не калибрована, возможны неоднозначные прогнозы. Ввод ограничен 500 символами, неверный тип отклоняется. Все данные искусственные, секретов нет. Полный порядок проверки в README.

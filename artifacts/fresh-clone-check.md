# Проверка чистого клонирования, 20 декабря 2026 года

Публичный репозиторий был клонирован без авторизации в две новые временные директории. Проверенный commit реализации `d16b97e6e34634e5c64b31f87452c482395c94c8`. В каждом клоне изначально отсутствовали `.state`, `.runtime`, `.airflow`, `.airflow-venv` и выпущенные модели.

## Результаты

| Проверка | Фактический результат |
|---|---|
| GitHub Actions на Ubuntu | [success](https://github.com/kimlesa/signal-desk/actions/runs/50635793391) |
| Сборка Docker из чистого клона | `docker build --no-cache`, Python 3.11.14, linux/arm64, успешно |
| Тесты в новом Linux-окружении | 8 passed |
| Baseline | accuracy 0.9375, gate pass, Registry v1 |
| Candidate | accuracy 1.0, gate pass, Registry v2 |
| Degraded | accuracy 0.25, gate blocked, релиз отсутствует |
| Повтор candidate | опубликованная версия переиспользована |
| Docker API и веб-интерфейс | `/`, `/docs`, `/openapi.json`, `/health`, `/version`, `/predict` работают, пустой ввод возвращает 422 |
| Откат Docker | candidate-v2 → baseline-v1 → candidate-v2, smoke-test каждого запуска успешно |
| MLflow UI и Registry | experiment `signal-desk-routing`, 3 новых runs, модель v2 загружена из Registry и вернула `payments` |
| Airflow 2.10.5, новая SQLite | candidate success → degraded failed → candidate success с теми же артефактами |
| Полный Docker-стенд, второй чистый клон | Airflow standalone запустил обучение планировщиком, MLflow зарегистрировал выпуск, FastAPI загрузил его и вернул `access` для обращения о входе после смены телефона |

Первый Linux-эксперимент создал run candidate `55c383a8ceb945bbacc03b23df67f76e`. При проверке полного стенда через scheduler создан отдельный выпуск `airflow-6e2814ab9e45d639`, MLflow run `4333c78c01bf416090192c426493c9fd`. Все результаты получены повторным обучением из файлов чистого клона.

Проверка выполнялась на Mac с Apple Silicon и Docker Desktop. Для Docker-сборок использовался доверенный CA текущей сети через BuildKit secret (`pip_ca`). При обычном доверии к TLS дополнительный сертификат не нужен. Временные имена образов, контейнеров и порты отличались от основной установки, чтобы проверить компоненты независимо.

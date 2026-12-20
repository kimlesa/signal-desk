FROM python:3.11.14-slim-bookworm AS build
WORKDIR /app
COPY requirements*.txt ./
RUN --mount=type=secret,id=pip_ca,required=false \
    if [ -f /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi; \
    pip install --no-cache-dir -r requirements.txt
COPY app app
COPY data data
COPY eval eval
COPY pipeline pipeline
RUN python -m pipeline run --variant baseline --run-key baseline-v1 && \
    python -m pipeline run --variant candidate --run-key candidate-v2

FROM python:3.11.14-slim-bookworm
WORKDIR /app
COPY requirements-runtime.txt ./
RUN --mount=type=secret,id=pip_ca,required=false \
    if [ -f /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi; \
    pip install --no-cache-dir -r requirements-runtime.txt
COPY app app
COPY pipeline/__init__.py pipeline/store.py pipeline/
COPY --from=build /app/.state/releases .state/releases
COPY --from=build /app/.state/active.json .state/active.json
ENV SIGNAL_STATE=/app/.state PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

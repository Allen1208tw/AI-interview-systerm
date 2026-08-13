FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN apt-get update \
    && apt-get install --no-install-recommends -y docker.io docker-cli \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir --upgrade "pip>=26.1.2" \
    && python -m pip install --no-cache-dir .
CMD ["uvicorn", "controller.app:app", "--host", "0.0.0.0", "--port", "8080"]

FROM docker.io/twinproduction/gatus:latest AS gatus

FROM docker.io/library/python:3.14-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY tooling/pyproject.toml tooling/uv.lock ./
RUN uv sync --frozen --no-dev
COPY --from=gatus /gatus /usr/local/bin/gatus
COPY editor/src ./src
ENV PATH="/app/.venv/bin:$PATH" PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1
USER 1000:1000
EXPOSE 8000
CMD ["uvicorn", "status_editor.main:app", "--host", "0.0.0.0", "--port", "8000"]

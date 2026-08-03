FROM python:3.12-slim

# Node.js (LTS, v20+) is required because src/integration/azure_boards/agent.py
# launches the Azure DevOps MCP server at runtime.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates gnupg \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && node --version \
    && npx --version \
    && apt-get purge -y --auto-remove curl gnupg \
    && rm -rf /var/lib/apt/lists/*

# Pre-install the MCP server at build time (pinned to the version already in
# use) so agent.py invokes its bin directly instead of `npx -y`, which does a
# registry version-check over the network on every tool call — that per-call
# lookup was the source of the latency/flakiness this pin fixes.
RUN npm install -g @azure-devops/mcp@2.9.0

RUN pip install --no-cache-dir poetry

WORKDIR /app

# Copy dependency manifests first so Docker's layer cache only re-runs
# `poetry install` when pyproject.toml/poetry.lock actually change.
COPY pyproject.toml poetry.lock ./

RUN poetry config virtualenvs.create false \
    && poetry install --no-root --only main

COPY src/ ./src/
COPY static/ ./static/

ENV API_HOST=0.0.0.0
ENV API_PORT=8000
ENV PYTHONPATH=/app

EXPOSE 8000

CMD ["python", "src/main.py"]

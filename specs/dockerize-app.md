# Feature: Dockerize the Application

## Goal
Package the FastAPI app (and all its dependencies, including Node.js for
the Boards Agent's npx-launched MCP server) into a Docker image that can
be built and pushed to a container registry (ACR), so it can run
identically across testing/staging/production environments.

## Scope
New file: Dockerfile at repo root. New file: .dockerignore at repo root.
No changes to any application code.

## Approach

### Base image
Use `python:3.12-slim` as the base (matches pyproject.toml's
`requires-python = ">=3.12,<4.0"`).

### Node.js
Install Node.js (LTS, v20+) inside the image via NodeSource's setup
script or the official approach for Debian-slim images — required
because src/integration/azure_boards/agent.py launches
`npx -y @azure-devops/mcp ...` at runtime. Verify `node --version` and
`npx --version` both work at the end of this stage.

### Python dependencies
Install Poetry, then use `poetry install --no-root --only main` (exclude
the `dev` group — black/ruff aren't needed at runtime) to install
dependencies from pyproject.toml/poetry.lock. Copy poetry.lock and
pyproject.toml first, install dependencies, THEN copy the rest of the
source — this way Docker's layer caching means dependency installs are
only re-run when pyproject.toml/poetry.lock actually change, not on
every code change (standard Docker best practice, keeps rebuilds fast).

### App code
Copy src/ into the image. Do NOT copy: tests/, scripts/, specs/, data/,
.venv/, __pycache__/, .git/ (use .dockerignore for this — see below).

### Environment / secrets
Do NOT bake any .env values or secrets into the image. The app already
reads all config via os.environ (see src/hitl/review.py,
src/integration/azure_boards/agent.py, etc.) — secrets will be injected
at container-run time by whatever platform runs the image (Azure
Container Apps environment variables/secrets), not baked into the image
itself. Do not COPY .env into the image; add it to .dockerignore.

### Entrypoint
`CMD` should run the app the same way `poetry run python src/main.py`
does today — respecting the existing API_HOST/API_PORT environment
variable convention already in src/main.py. Expose port 8000 (the
existing default).

### .dockerignore
Exclude: .venv/, __pycache__/, .git/, data/, tests/, scripts/, specs/,
.env, *.md (except README.md if the build needs it), .pytest_cache/,
any other local-only artifacts that don't belong in a production image.

## Success Criteria
- `docker build -t aicopilot-backend .` completes successfully.
- `docker run -p 8000:8000 --env-file .env aicopilot-backend` starts the
  app, and `http://localhost:8000/docs` is reachable from the host
  machine, matching current local (non-Docker) behavior.
- Inside the running container, `node --version` and `npx --version`
  both work (confirms the Boards Agent's npx dependency is satisfied).
- The built image does not contain .env, tests/, scripts/, specs/, or
  .git/ (confirm via `docker run --rm aicopilot-backend ls -la /app` or
  equivalent, adjusting for whatever WORKDIR is chosen).

## Explicitly Out of Scope
- Any CI/CD pipeline (GitHub Actions / Azure Pipelines) that builds and
  pushes this image — that's the next step after this one.
- Multi-stage build optimization for image size — a single reasonable
  stage is fine for now; can be revisited later if image size becomes a
  real problem (torch + sentence-transformers dependencies will make
  this a fairly large image regardless).
- Azure Container Apps configuration itself — this spec only produces
  the Dockerfile, not the deployment target.

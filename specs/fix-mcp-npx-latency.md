# Feature: Pre-install Azure DevOps MCP Package to Fix Slow/Flaky Boards Agent Calls

## Problem
`_get_mcp_client()` in src/integration/azure_boards/agent.py launches the
MCP server via `npx -y @azure-devops/mcp ...`. Each individual tool call
(wit_query_by_wiql, wit_get_work_item, wit_create_work_item) spawns a new
subprocess, and `npx -y` performs a registry version-check over the network
every single time, even if the package is already cached locally. In the
deployed cloud environment, this causes noticeable per-call latency and
intermittent tool-call failures (matches the previously-observed "Boards
Agent finished without calling..." error), consistent with occasional
registry-lookup slowness or timeouts inside the container.

## Scope
Dockerfile (pre-install the package at build time) and
src/integration/azure_boards/agent.py (change how the MCP server is
launched to use the pre-installed binary instead of npx -y). No changes
to the agent's decision logic, tool-calling flow, or field mapping.

## Approach

### 1. Dockerfile
After the existing Node.js install step, add a global npm install of the
exact package used today:

```
RUN npm install -g @azure-devops/mcp
```

Pin to the same major version already in use (check current behavior
first — do not silently change which server version is used; if a
specific version needs pinning, use the version currently resolved by
`npx -y @azure-devops/mcp` locally as of this change, e.g.
`@azure-devops/mcp@<version>`).

### 2. src/integration/azure_boards/agent.py — `_get_mcp_client()`
Change the launch command from `npx -y @azure-devops/mcp ...` to invoking
the now-globally-installed binary directly — check what binary name the
package exposes (likely a bin script, e.g. `azure-devops-mcp` or similar;
do not guess — after adding the npm install step, inspect what command
becomes available, e.g. via `npm list -g` or checking the package's
`package.json` bin field) and use that as `command`, with `args` adjusted
accordingly (org, --authentication, pat — same as today, just without
the npx/-y wrapper).

## Success Criteria
- Approving an item in the deployed (testing) environment completes
  noticeably faster than before (no per-tool-call registry lookup).
- No network egress to the npm registry happens at runtime for this
  MCP server — only at Docker build time.
- The existing offline tests in tests/test_agent.py continue to pass
  unchanged (they mock `_get_agent`/`_get_mcp_client`, not the actual
  subprocess launch, so this change shouldn't affect them — verify this
  is still true after the change).
- A manual smoke test (scripts/smoke_test_boards_agent.py, run against
  the deployed environment or locally with the new Dockerfile) still
  successfully creates/finds a work item, confirming the pre-installed
  binary launches and behaves identically to the npx-launched version.

## Explicitly Out of Scope
- Any change to retry/backoff logic for tool calls — this fix removes
  the main source of latency/flakiness at its root (the npx registry
  lookup), rather than adding retries around a slow path.
- Upgrading to a newer version of @azure-devops/mcp — pin to the
  currently-used version to avoid introducing unrelated behavior changes
  in the same fix.

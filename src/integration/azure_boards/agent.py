"""Boards Agent: tool-calling LangGraph agent that pushes approved items into
Azure Boards via Microsoft's official Azure DevOps MCP server
(github.com/microsoft/azure-devops-mcp, package @azure-devops/mcp), launched
over stdio via its pre-installed `mcp-server-azuredevops` bin (see
Dockerfile — installed globally at build time, pinned to the same version,
so no npx registry lookup happens per tool call). No custom MCP server is
written for this project.

See specs/mcp1-azure-boards.md for the full design and
specs/fix-mcp-npx-latency.md for why this doesn't launch via `npx -y`.
"""

import asyncio
import json
import os

from dotenv import load_dotenv
from langchain_core.messages import ToolMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_openai import AzureChatOpenAI
from langgraph.prebuilt import create_react_agent

from src.embeddings.embedder import AZURE_OPENAI_API_VERSION
from src.models.schemas import ValidatedItem

load_dotenv()

PRIORITY_MAP = {"high": 1, "medium": 2, "low": 3}
DEFAULT_PRIORITY = 3
TYPE_MAP = {"bug": "Bug"}
DEFAULT_TYPE = "Task"

_agent = None


def _get_mcp_client() -> MultiServerMCPClient:
    org = os.environ["AZURE_DEVOPS_ORG"]
    return MultiServerMCPClient(
        {
            "azure_boards": {
                "transport": "stdio",
                "command": "mcp-server-azuredevops",
                "args": [org, "--authentication", "pat"],
                "env": dict(os.environ),
            }
        }
    )


def _system_prompt(project: str) -> str:
    return (
        "You push a single approved action item into Azure Boards using the "
        "official Azure DevOps MCP server's tools.\n\n"
        f'Always pass project="{project}" to every tool call — never omit '
        "it and never ask the user for it, since there is no interactive "
        "user available to answer a project-selection prompt.\n\n"
        "You will be given a `wiql` query, a `workItemType`, and a `fields` "
        "array. Steps:\n"
        f'1. Call wit_query_by_wiql with the given `wiql` and project="{project}" '
        "to check whether a matching work item already exists.\n"
        "2. If the result's workItems list is non-empty, call wit_get_work_item "
        f'with id=<the first workItems entry\'s id> and project="{project}" to '
        "fetch its full details, then stop — do not create a new work item.\n"
        "3. If the result's workItems list is empty, call wit_create_work_item "
        f'with the given `workItemType`, the given `fields`, and project="{project}" '
        "to create a new one.\n\n"
        "Never call wit_create_work_item without first calling wit_query_by_wiql "
        "for the same item, and never call it if a match was found."
    )


async def _get_agent():
    global _agent
    if _agent is None:
        tools = await _get_mcp_client().get_tools()
        chat_model = AzureChatOpenAI(
            azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
            api_key=os.environ["AZURE_OPENAI_API_KEY"],
            api_version=AZURE_OPENAI_API_VERSION,
            azure_deployment=os.environ["AZURE_OPENAI_CHAT_DEPLOYMENT"],
        )
        project = os.environ["AZURE_DEVOPS_PROJECT"]
        _agent = create_react_agent(chat_model, tools, prompt=_system_prompt(project))
    return _agent


def _build_fields(item) -> list[dict]:
    fields = [{"name": "System.Title", "value": item.task}]
    description = item.source_snippet
    if item.owner is not None:
        # The Azure DevOps MCP server (all domains enabled) exposes no
        # identity/member-lookup tool, so a free-text owner name can never
        # be confidently resolved to a real org member here. Rather than
        # pass it straight to System.AssignedTo (silently dropped by Azure
        # DevOps if it doesn't match a real identity), surface it in the
        # description so it's never silently lost.
        description = (
            f"[Suggested owner from transcript: {item.owner} — not found or "
            f"ambiguous in Azure DevOps org, please assign manually]\n"
            f"{description}"
        )
    fields.append({"name": "System.Description", "value": description})
    fields.append(
        {
            "name": "Microsoft.VSTS.Common.Priority",
            "value": str(
                PRIORITY_MAP.get(
                    (item.priority or "").strip().lower(), DEFAULT_PRIORITY
                )
            ),
        }
    )
    return fields


def _work_item_type(item) -> str:
    return TYPE_MAP.get((item.type or "").strip().lower(), DEFAULT_TYPE)


def _item_message(item: ValidatedItem) -> str:
    action_item = item.item
    escaped_title = action_item.task.replace("'", "''")
    wiql = f"SELECT [System.Id] FROM WorkItems WHERE [System.Title] = '{escaped_title}'"

    return (
        f"wiql: {wiql}\n"
        f"workItemType: {_work_item_type(action_item)}\n"
        f"fields: {json.dumps(_build_fields(action_item))}"
    )


def _parse_json_content(text: str) -> dict | None:
    """Parse a tool's text content as JSON.

    wit_query_by_wiql wraps its result in a random-hash "untrusted content"
    delimiter as a prompt-injection guard (e.g. "<<hash>> [UNTRUSTED ...]
    <<hash>>{...}<</hash>>"); wit_get_work_item/wit_create_work_item return
    plain JSON with no wrapper. Neither wrapper contains braces, so slicing
    from the first '{' to the last '}' strips it in both cases.
    """
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        return None
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None


def _tool_json(messages: list, tool_name: str) -> dict | None:
    """Find the given tool's call in the agent's message history and parse
    its JSON payload, or None if that tool was never called."""
    for message in messages:
        if not isinstance(message, ToolMessage) or message.name != tool_name:
            continue
        content = message.content
        if isinstance(content, list):
            text = "".join(
                block.get("text", "") for block in content if isinstance(block, dict)
            )
        else:
            text = str(content)
        return _parse_json_content(text)
    return None


def _parse_agent_result(result: dict) -> dict:
    messages = result["messages"]

    created = _tool_json(messages, "wit_create_work_item")
    if created:
        return {"status": "created", "work_item": created}

    wiql_result = _tool_json(messages, "wit_query_by_wiql")
    work_items = (wiql_result or {}).get("workItems") or []
    if work_items:
        found = _tool_json(messages, "wit_get_work_item")
        if found:
            return {"status": "duplicate", "work_item": found}

    raise RuntimeError(
        "Boards Agent finished without calling wit_query_by_wiql/"
        "wit_get_work_item or wit_create_work_item for the item"
    )


async def _push_item(item: ValidatedItem) -> dict:
    agent = await _get_agent()
    result = await agent.ainvoke(
        {"messages": [{"role": "user", "content": _item_message(item)}]}
    )
    return _parse_agent_result(result)


async def _push_all(items: list[ValidatedItem]) -> list[dict]:
    return [await _push_item(item) for item in items]


def push_to_boards(items: list[ValidatedItem]) -> list[dict]:
    """
    Push already-approved items into Azure Boards, one at a time, via the
    tool-calling Boards Agent.

    Input:
        items (list[ValidatedItem]): Already-approved items. Empty list is
            valid input (nothing to push), not an error.

    Output:
        list[dict]: One entry per input item, same order, each either
            {"status": "created", "work_item": {...}} or
            {"status": "duplicate", "work_item": {...}}.

    Purpose:
        For each item, the agent decides whether to call wit_get_work_item
        (after a wit_query_by_wiql match) or wit_create_work_item, based on
        the lookup result, rather than following a fixed sequence. See
        specs/mcp1-azure-boards.md.
    """
    if not items:
        return []
    return asyncio.run(_push_all(items))

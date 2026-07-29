"""Diagnostic: run the Boards Agent for one item and print its full message
history, so we can see exactly what (if anything) the LLM did — whether it
called a tool, what the tool returned, or if it just replied with text.

Run from repo root (PowerShell):
    $env:PYTHONPATH="."
    poetry run python scripts/diagnose_boards_agent.py
"""

import asyncio
import sys

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from src.integration.azure_boards.agent import _get_agent, _item_message
from src.models.schemas import ActionItem, ValidatedItem

item = ValidatedItem(
    item=ActionItem(
        task="[DIAGNOSTIC] Boards agent trace test",
        owner=None,
        priority="medium",
        type="task",
        source_snippet="Diagnostic run to inspect the agent's message history.",
    ),
    flags=[],
    confidence="high",
    needs_review=False,
)


async def main():
    agent = await _get_agent()
    result = await agent.ainvoke(
        {"messages": [{"role": "user", "content": _item_message(item)}]}
    )
    print(f"\nTotal messages: {len(result['messages'])}\n")
    for i, message in enumerate(result["messages"]):
        print("=" * 70)
        print(f"[{i}] {type(message).__name__} | name={getattr(message, 'name', None)}")
        content = message.content
        if isinstance(content, list):
            for block in content:
                print(block)
        else:
            print(content)
        tool_calls = getattr(message, "tool_calls", None)
        if tool_calls:
            print(f"tool_calls: {tool_calls}")


asyncio.run(main())

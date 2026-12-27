"""Change your mind: the old rule stops coming back, and the record says why.

Runs three separate AMB server processes against one throwaway store:

1. Session 1 stores a decision with its reason.
2. Session 2 changes the decision with ``revise``.
3. Session 3 starts cold and asks a question in plain words.

Session 3 gets back only the current decision, with its reason and a link to
the record it replaced. ``memory trail`` then prints the decision the way an ADR
reads, with both versions. Your real store is not touched.

From a clone of this repository, with uv installed:

    uv run --no-project --with agent-memory-bridge python examples/quickstart/changed_decision.py
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

NAMESPACE = "project:checkout-app"


def _env(home: str) -> dict[str, str]:
    """Drop the caller's AMB settings, so that nothing but the throwaway store is used."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("AGENT_MEMORY_BRIDGE_")}
    return {**env, "AGENT_MEMORY_BRIDGE_HOME": home, "AGENT_MEMORY_BRIDGE_CONFIG": os.path.join(home, "config.toml")}


async def call(home: str, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Start a fresh AMB server process, make one tool call, and shut it down."""
    params = StdioServerParameters(
        command=sys.executable,
        args=["-I", "-m", "agent_mem_bridge", "serve"],
        env=_env(home),
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(tool, arguments)
            return json.loads(result.content[0].text)


async def main() -> None:
    with tempfile.TemporaryDirectory(prefix="amb-demo-") as home:
        print("Session 1: the team decides on an error format")
        first = await call(
            home,
            "store",
            {
                "namespace": NAMESPACE,
                "kind": "memory",
                "actor": "sam",
                "title": "API error format",
                "content": (
                    "record_type: decision\n"
                    "claim: API errors use our custom {code, message} JSON shape.\n"
                    "reason: Mobile app v1 can only parse that shape.\n"
                    "source: user-direction"
                ),
            },
        )
        print(f"  stored {first['id']}\n")

        print("Session 2: mobile v1 is retired, so the decision changes")
        second = await call(
            home,
            "revise",
            {
                "id": first["id"],
                "actor": "sam",
                "replacement_content": (
                    "record_type: decision\n"
                    "claim: API errors return RFC 9457 problem+json.\n"
                    "reason: Mobile v1 is retired and every client now parses problem+json.\n"
                    "source: user-direction"
                ),
                "reason": "Mobile v1 was retired.",
            },
        )
        print(f"  {second['predecessor_id']} replaced by {second['successor_id']}\n")

        print("Session 3: a cold session asks in plain words")
        recalled = await call(
            home,
            "recall",
            {"namespace": NAMESPACE, "query": "How should API errors be formatted?"},
        )
        print(f"  records returned: {recalled['count']}")
        for item in recalled["items"]:
            for line in item["content"].splitlines():
                print(f"  {line}")
            print(f"  lineage: {item['lineage_status']}")

        old_rule_returned = any(item["id"] == first["id"] for item in recalled["items"])
        print(f"\nOld rule returned: {'yes' if old_rule_returned else 'no'}\n")

        print("The decision, as an ADR:\n", flush=True)
        subprocess.run(
            [sys.executable, "-I", "-m", "agent_mem_bridge", "memory", "trail", second["successor_id"]],
            env=_env(home),
            check=True,
        )


if __name__ == "__main__":
    asyncio.run(main())

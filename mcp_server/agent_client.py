import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
from typing import Any

from dotenv import load_dotenv
from groq import Groq
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

load_dotenv()

MODEL_NAME = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _mcp_tool_to_groq_schema(mcp_tool: Any) -> dict[str, Any]:
    """Convert an MCP Tool object (v1 camelCase or v2 snake_case) into a Groq/OpenAI tool spec."""
    schema = getattr(mcp_tool, "input_schema", None) or getattr(
        mcp_tool, "inputSchema", {"type": "object", "properties": {}}
    )
    return {
        "type": "function",
        "function": {
            "name": mcp_tool.name,
            "description": mcp_tool.description or "",
            "parameters": schema,
        },
    }


def _extract_mcp_text(call_result: Any) -> str:
    parts = []
    for block in getattr(call_result, "content", []):
        text = getattr(block, "text", None)
        parts.append(text if text is not None else str(block))
    return "\n".join(parts) if parts else str(call_result)


async def run_mcp_agent(prompts: list[str]) -> None:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        sys.exit("Error: GROQ_API_KEY is missing from your .env file.")

    client = Groq(api_key=api_key)

    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_server.server"],
        cwd=str(PROJECT_ROOT),
        env=os.environ.copy(),
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # 1. Discover tools & resources dynamically from the MCP server
            tools_resp = await session.list_tools()
            resources_resp = await session.list_resources()
            groq_tools = [_mcp_tool_to_groq_schema(t) for t in tools_resp.tools]

            print("=== Connected to CareVoice OpsPilot MCP Server ===")
            print("Discovered MCP Tools    :", [t.name for t in tools_resp.tools])
            print("Discovered MCP Resources:", [str(r.uri) for r in resources_resp.resources])

            # 2. Run each prompt through the agent -> MCP tool loop
            for idx, user_prompt in enumerate(prompts, 1):
                print(f"\n-------------------- PROMPT {idx} --------------------")
                print(f"User: {user_prompt}")

                messages: list[dict[str, Any]] = [
                    {
                        "role": "system",
                        "content": (
                            "You are the OpsPilot hospital assistant connected to an MCP tool server. "
                            "Use `search_manuals` for hospital policies, tariffs, and equipment SOPs (cite [source, page X]). "
                            "Use `create_service_ticket` ONLY when asked to open/create a maintenance ticket."
                        ),
                    },
                    {"role": "user", "content": user_prompt},
                ]

                for step in range(1, 6):
                    resp = client.chat.completions.create(
                        model=MODEL_NAME,
                        temperature=0.0,
                        messages=messages,
                        tools=groq_tools,
                        tool_choice="auto",
                    )
                    msg = resp.choices[0].message

                    if not msg.tool_calls:
                        print(f"[Agent Step {step}] Final Answer:\n{msg.content}")
                        break

                    # Record assistant tool request
                    messages.append(
                        {
                            "role": "assistant",
                            "content": msg.content or "",
                            "tool_calls": [
                                {
                                    "id": tc.id,
                                    "type": "function",
                                    "function": {
                                        "name": tc.function.name,
                                        "arguments": tc.function.arguments,
                                    },
                                }
                                for tc in msg.tool_calls
                            ],
                        }
                    )

                    # Execute every requested tool OVER MCP (session.call_tool)
                    for tc in msg.tool_calls:
                        tool_name = tc.function.name
                        args = json.loads(tc.function.arguments or "{}")
                        print(f"[Agent Step {step}] Calling MCP tool -> {tool_name}({args})")

                        mcp_result = await session.call_tool(tool_name, arguments=args)
                        tool_output = _extract_mcp_text(mcp_result)
                        preview = tool_output.replace("\n", " ")[:140]
                        print(f"  [MCP Result] {preview}...")

                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc.id,
                                "content": tool_output,
                            }
                        )

            # 3. Verify read-only MCP Resource reflects newly created ticket
            res_read = await session.read_resource("hospital://tickets/open")
            res_text = res_read.contents[0].text
            print("\n=== Read MCP Resource: hospital://tickets/open ===")
            print(res_text)


def main() -> None:
    parser = argparse.ArgumentParser(description="Connect Groq OpsPilot agent to the CareVoice MCP server")
    parser.add_argument("prompt", nargs="?", help="Optional single prompt; runs 3 default demo prompts if omitted")
    args = parser.parse_args()

    default_prompts = [
        "What is the emergency SOP and SLA if a ZOLL-R3 defibrillator shows ERR-BAT-09?",
        "Create a Tier-1 Critical service ticket for a ZOLL-R3 Defibrillator in Emergency Bay 3 displaying ERR-BAT-09.",
        "Check the SOP for blood bank fridge BBR-400 exceeding 8C, and log a Tier-1 Critical ticket for BBR-400 in Blood Bank Wing B reading 9.5C.",
    ]
    prompts = [args.prompt] if args.prompt else default_prompts
    asyncio.run(run_mcp_agent(prompts))


if __name__ == "__main__":
    main()

import argparse
import os
import sys
from typing import Annotated, Any, TypedDict

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_groq import ChatGroq
from langfuse import Langfuse
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from langgraph.types import Command, interrupt

from day10_rag.pii import mask_pii
from day14_agent.tools import ALL_TOOLS

load_dotenv()

MODEL_NAME = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
MAX_STEPS = 6

SYSTEM_PROMPT = """You are OpsPilot, a grounded hospital operations and CareVoice policy assistant.

Tool rules:
1. Use `rag_search` for hospital OPD policies, billing/TPA tariffs, and biomedical equipment SOPs/SLAs.
   - Cite sources inline as [source, page X] from the retrieved text.
   - If `rag_search` returns NO_RELEVANT_DOCUMENTS_FOUND, state clearly that you don't know based on the available hospital documents.
2. Use `ticket_lookup` to check existing hospital maintenance tickets (e.g., TKT-101, TKT-102, or ALL).
3. Use `calculator` for any billing totals, multi-day tariff math, or fee calculations—never do mental math.
4. Use `create_ticket` ONLY when the user explicitly asks to open/create/log a new maintenance ticket.
   - If a human reviewer rejects a ticket creation request, accept the rejection politely and confirm no ticket was created.
5. Keep answers concise, factual, and grounded strictly in tool outputs."""


class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    steps: int
    approval_status: str


def build_agent_graph(max_steps: int = MAX_STEPS):
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        sys.exit("Error: GROQ_API_KEY is missing from your .env file.")

    llm = ChatGroq(model=MODEL_NAME, temperature=0.0, api_key=api_key, max_retries=4)
    llm_with_tools = llm.bind_tools(ALL_TOOLS)
    tool_node = ToolNode(ALL_TOOLS)

    def agent_node(state: AgentState) -> dict[str, Any]:
        current_steps = state.get("steps", 0)
        if current_steps >= max_steps:
            return {
                "messages": [
                    AIMessage(
                        content=(
                            f"Stopped: reached the maximum agent step limit ({max_steps}). "
                            "Please clarify or narrow your request."
                        )
                    )
                ],
                "steps": current_steps,
                "approval_status": "",
            }

        msgs = list(state["messages"])
        if not msgs or not isinstance(msgs[0], SystemMessage):
            msgs = [SystemMessage(content=SYSTEM_PROMPT)] + msgs

        response = llm_with_tools.invoke(msgs)
        return {
            "messages": [response],
            "steps": current_steps + 1,
            "approval_status": "",
        }

    def route_after_agent(state: AgentState) -> str:
        last = state["messages"][-1]
        if isinstance(last, AIMessage) and last.tool_calls:
            if any(tc["name"] == "create_ticket" for tc in last.tool_calls):
                return "human_approval"
            return "tools"
        return END

    def human_approval_node(state: AgentState) -> dict[str, Any]:
        last = state["messages"][-1]
        assert isinstance(last, AIMessage) and last.tool_calls
        pending = [tc for tc in last.tool_calls if tc["name"] == "create_ticket"]

        # Pause graph execution and surface exact action details to the human reviewer
        decision = interrupt(
            {
                "action": "create_ticket",
                "prompt": "Human approval required before creating a hospital ticket.",
                "details": [tc["args"] for tc in pending],
            }
        )

        if str(decision).strip().lower() in {"approve", "approved", "yes", "y", "true"}:
            return {"approval_status": "approved"}

        # Important: reply to EVERY tool_call_id so the LLM chat history stays valid
        rejections = [
            ToolMessage(
                tool_call_id=tc["id"],
                name=tc["name"],
                content="ACTION_REJECTED_BY_HUMAN: Human reviewer declined ticket creation. Inform the user that no ticket was created.",
            )
            for tc in last.tool_calls
        ]
        return {"approval_status": "rejected", "messages": rejections}

    def route_after_approval(state: AgentState) -> str:
        return "tools" if state.get("approval_status") == "approved" else "agent"

    builder = StateGraph(AgentState)
    builder.add_node("agent", agent_node)
    builder.add_node("tools", tool_node)
    builder.add_node("human_approval", human_approval_node)

    builder.add_edge(START, "agent")
    builder.add_conditional_edges(
        "agent",
        route_after_agent,
        {"tools": "tools", "human_approval": "human_approval", END: END},
    )
    builder.add_conditional_edges(
        "human_approval",
        route_after_approval,
        {"tools": "tools", "agent": "agent"},
    )
    builder.add_edge("tools", "agent")

    return builder.compile(checkpointer=InMemorySaver())


def _log_langfuse(
    query: str,
    answer: str,
    tools_called: list[str],
    trace_lines: list[str],
    interrupted: bool,
    thread_id: str,
) -> None:
    if not (os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY")):
        return
    try:
        lf = Langfuse()
        if hasattr(lf, "start_as_current_span"):
            with lf.start_as_current_span(
                name="opspilot-langgraph-agent",
                input={"query": query, "thread_id": thread_id},
                metadata={"tools_called": tools_called, "interrupted": interrupted, "model": MODEL_NAME},
            ) as span:
                span.update(output={"answer": answer, "trace": trace_lines})
        elif hasattr(lf, "start_as_current_observation"):
            with lf.start_as_current_observation(
                as_type="span",
                name="opspilot-langgraph-agent",
                input={"query": query, "thread_id": thread_id},
                metadata={"tools_called": tools_called, "interrupted": interrupted, "model": MODEL_NAME},
            ) as span:
                span.update(output={"answer": answer, "trace": trace_lines})
        elif hasattr(lf, "trace"):
            lf.trace(
                name="opspilot-langgraph-agent",
                input={"query": query, "thread_id": thread_id},
                output={"answer": answer, "trace": trace_lines},
                metadata={"tools_called": tools_called, "interrupted": interrupted},
            )
        lf.flush()
    except Exception:
        pass


def run_turn(
    graph: Any,
    raw_query: str,
    thread_id: str,
    auto_decision: str | None = None,
    recursion_limit: int = 12,
    verbose: bool = True,
) -> dict[str, Any]:
    """Run one user turn, printing a visible state trace and handling human-approval interrupts."""
    masked_q = mask_pii(raw_query).masked_text
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": recursion_limit}

    trace_lines: list[str] = []
    tools_called: list[str] = []
    interrupted = False
    interrupt_payload: Any = None
    final_answer = ""

    def record(line: str) -> None:
        trace_lines.append(line)
        if verbose:
            print(line)

    def consume_stream(stream_input: Any) -> bool:
        nonlocal interrupted, interrupt_payload, final_answer
        paused = False
        for chunk in graph.stream(stream_input, config=config, stream_mode="updates"):
            if "__interrupt__" in chunk:
                interrupted = True
                paused = True
                interrupt_payload = chunk["__interrupt__"][0].value
                record(f"  [INTERRUPT -> human_approval] {interrupt_payload}")
                continue

            for node_name, update in chunk.items():
                if not isinstance(update, dict):
                    continue
                if node_name == "agent":
                    step_num = update.get("steps", "?")
                    msg = update["messages"][-1]
                    if isinstance(msg, AIMessage) and msg.tool_calls:
                        calls_str = ", ".join(f"{tc['name']}({tc['args']})" for tc in msg.tool_calls)
                        for tc in msg.tool_calls:
                            tools_called.append(tc["name"])
                        record(f"  [NODE: agent | step={step_num}] -> tool_calls: {calls_str}")
                    else:
                        final_answer = str(msg.content).strip()
                        record(f"  [NODE: agent | step={step_num}] -> FINAL ANSWER")
                elif node_name == "tools":
                    for tm in update.get("messages", []):
                        preview = str(tm.content).replace("\n", " ")[:120]
                        record(f"  [NODE: tools | {tm.name}] -> {preview}...")
                elif node_name == "human_approval":
                    status = update.get("approval_status", "unknown")
                    record(f"  [NODE: human_approval] -> decision={status}")
        return paused

    record(f"[START | thread={thread_id}] User: {masked_q}")
    try:
        paused = consume_stream(
            {"messages": [HumanMessage(content=masked_q)], "steps": 0, "approval_status": ""}
        )
        while paused:
            if auto_decision is not None:
                decision = auto_decision
                record(f"  [HUMAN RESUME (auto)] -> {decision}")
            else:
                decision = input("\nApprove ticket creation? [approve/reject]: ").strip() or "reject"
                record(f"  [HUMAN RESUME] -> {decision}")
            paused = consume_stream(Command(resume=decision))
    except GraphRecursionError:
        final_answer = "Stopped: hit graph recursion limit."
        record("  [GUARDRAIL] GraphRecursionError triggered — halted loop safely.")

    _log_langfuse(masked_q, final_answer, tools_called, trace_lines, interrupted, thread_id)
    return {
        "query": masked_q,
        "answer": final_answer,
        "tools_called": tools_called,
        "interrupted": interrupted,
        "interrupt_payload": interrupt_payload,
        "trace": trace_lines,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="OpsPilot LangGraph Agent CLI")
    parser.add_argument("query", nargs="?", help="Single prompt (omit for interactive multi-turn CLI)")
    parser.add_argument("--thread", default="cli-session-1", help="Thread ID for conversation memory")
    parser.add_argument("--diagram", action="store_true", help="Print the Mermaid graph diagram and exit")
    args = parser.parse_args()

    graph = build_agent_graph()

    if args.diagram:
        print(graph.get_graph().draw_mermaid())
        return

    if args.query:
        res = run_turn(graph, args.query, thread_id=args.thread)
        print(f"\nAnswer:\n{res['answer']}\n")
        return

    print(f"OpsPilot LangGraph Agent (thread={args.thread} | type 'exit' to quit)\n")
    while True:
        try:
            q = input("You> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q or q.lower() in {"exit", "quit"}:
            break
        res = run_turn(graph, q, thread_id=args.thread)
        print(f"\nOpsPilot> {res['answer']}\n")


if __name__ == "__main__":
    main()

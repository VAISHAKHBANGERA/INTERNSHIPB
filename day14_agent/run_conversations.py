from pathlib import Path
import time

from day14_agent.agent import MODEL_NAME, build_agent_graph, run_turn
from day14_agent.tools import TICKETS

OUT_MD = Path(__file__).parent / "conversations.md"


def _norm_text(text: str) -> str:
    """Normalize Unicode hyphens/apostrophes/spaces emitted by LLMs for string assertions."""
    for ch in ("\u2010", "\u2011", "\u2012", "\u2013", "\u2014"):
        text = text.replace(ch, "-")
    for ch in ("\u2018", "\u2019"):
        text = text.replace(ch, "'")
    return text.replace("\u202f", " ").lower()


def main() -> None:
    graph = build_agent_graph()

    tests = [
        {
            "id": 1,
            "name": "OPD Cancellation Fee (rag_search)",
            "thread": "conv-01",
            "turns": ["What is the cancellation fee if I cancel my OPD appointment 2 hours early?"],
            "auto_decision": None,
            "check": lambda r, before_cnt: "rag_search" in r["tools_called"] and "150" in r["answer"],
            "expectation": "Calls rag_search and cites Rs. 150 fee.",
        },
        {
            "id": 2,
            "name": "Biomedical Cold-Chain SOP (rag_search)",
            "thread": "conv-02",
            "turns": ["What must staff do if blood bank refrigerator BBR-400 exceeds 8C?"],
            "auto_decision": None,
            "check": lambda r, before_cnt: "rag_search" in r["tools_called"] and "bbr-401" in _norm_text(r["answer"]) and "10" in r["answer"],
            "expectation": "Calls rag_search and states transfer to BBR-401 within 10 minutes.",
        },
        {
            "id": 3,
            "name": "Active Ticket Lookup (ticket_lookup)",
            "thread": "conv-03",
            "turns": ["Check the status and assigned engineer for ticket TKT-101."],
            "auto_decision": None,
            "check": lambda r, before_cnt: "ticket_lookup" in r["tools_called"] and "rohan" in r["answer"].lower() and "progress" in r["answer"].lower(),
            "expectation": "Calls ticket_lookup and returns In Progress + Rohan Nair.",
        },
        {
            "id": 4,
            "name": "Missing Ticket Handling (ticket_lookup)",
            "thread": "conv-04",
            "turns": ["Look up hospital maintenance ticket TKT-999."],
            "auto_decision": None,
            "check": lambda r, before_cnt: "ticket_lookup" in r["tools_called"] and any(w in _norm_text(r["answer"]) for w in ["not found", "no maintenance ticket", "does not exist", "no ticket", "could not locate", "cannot find", "not locate"]),
            "expectation": "Calls ticket_lookup and clearly reports TKT-999 does not exist.",
        },
        {
            "id": 5,
            "name": "Pure Billing Math (calculator)",
            "thread": "conv-05",
            "turns": ["Calculate the total for 4 days at Rs. 3800 per day plus a Rs. 500 registration fee."],
            "auto_decision": None,
            "check": lambda r, before_cnt: "calculator" in r["tools_called"] and ("15700" in r["answer"].replace(",", "")),
            "expectation": "Calls calculator and returns Rs. 15,700.",
        },
        {
            "id": 6,
            "name": "Multi-Tool: Billing Rules + Math (rag_search + calculator)",
            "thread": "conv-06",
            "turns": ["Check our hospital room tariffs and calculate the total cost for 3 days in a Private Deluxe room plus 2 days in an ICU Suite."],
            "auto_decision": None,
            "check": lambda r, before_cnt: "rag_search" in r["tools_called"] and "calculator" in r["tools_called"] and ("50500" in r["answer"].replace(",", "").replace("{", "").replace("}", "")),
            "expectation": "Calls rag_search (7500 & 14000) + calculator and returns Rs. 50,500.",
        },
        {
            "id": 7,
            "name": "Multi-Tool: Ticket + SOP SLA (ticket_lookup + rag_search)",
            "thread": "conv-07",
            "turns": ["Look up ticket TKT-102 and check the equipment SOP to confirm the resolution SLA for that error code."],
            "auto_decision": None,
            "check": lambda r, before_cnt: "ticket_lookup" in r["tools_called"] and "rag_search" in r["tools_called"] and "2" in r["answer"],
            "expectation": "Calls ticket_lookup (ERR-BAT-09) + rag_search and reports 2-hour SLA.",
        },
        {
            "id": 8,
            "name": "Human-Approval Interrupt — APPROVED (create_ticket)",
            "thread": "conv-08",
            "turns": ["Please create a Tier-1 Critical maintenance ticket for PB-980 ICU Ventilator showing oxygen alarm in ICU Bed 4."],
            "auto_decision": "approve",
            "check": lambda r, before_cnt: r["interrupted"] and "create_ticket" in r["tools_called"] and len(TICKETS) == before_cnt + 1,
            "expectation": "Triggers interrupt(), resumes on 'approve', and creates a new ticket.",
        },
        {
            "id": 9,
            "name": "Human-Approval Interrupt — REJECTED (create_ticket)",
            "thread": "conv-09",
            "turns": ["Create a Tier-2 maintenance ticket for a broken coffee machine in the visitor lobby."],
            "auto_decision": "reject",
            "check": lambda r, before_cnt: r["interrupted"] and len(TICKETS) == before_cnt and any(w in _norm_text(r["answer"]) for w in ["declin", "reject", "not created", "cancel", "denied", "can't create", "cannot create", "not opened"]),
            "expectation": "Triggers interrupt(), resumes on 'reject', and creates NO ticket.",
        },
        {
            "id": 10,
            "name": "Multi-Turn Thread Memory (InMemorySaver)",
            "thread": "conv-10",
            "turns": [
                "Look up ticket TKT-103.",
                "What equipment model was that ticket for, and what is its repair SLA according to the SOP?",
            ],
            "auto_decision": None,
            "check": lambda r, before_cnt: "rag_search" in r["tools_called"] and "tutt-3870" in _norm_text(r["answer"]) and "8" in r["answer"],
            "expectation": "Remembers TKT-103 (TUTT-3870) from Turn 1 via thread_id and retrieves 8-hour SLA.",
        },
    ]

    results = []
    for t in tests:
        print(f"\n==================== TEST {t['id']:02d}: {t['name']} ====================")
        before_cnt = len(TICKETS)
        all_traces: list[str] = []
        all_tools: list[str] = []
        last_res = None

        for turn_prompt in t["turns"]:
            last_res = run_turn(
                graph=graph,
                raw_query=turn_prompt,
                thread_id=t["thread"],
                auto_decision=t["auto_decision"],
                verbose=True,
            )
            all_traces.extend(last_res["trace"])
            all_tools.extend(last_res["tools_called"])
            time.sleep(1.5)

        assert last_res is not None
        passed = bool(t["check"](last_res, before_cnt))
        status = "PASS" if passed else "FAIL"
        print(f"Result: {status}")

        results.append(
            {
                "id": t["id"],
                "name": t["name"],
                "turns": t["turns"],
                "expectation": t["expectation"],
                "tools": all_tools,
                "interrupted": last_res["interrupted"],
                "decision": t["auto_decision"] or "-",
                "answer": last_res["answer"],
                "trace": all_traces,
                "status": status,
            }
        )

    pass_count = sum(1 for r in results if r["status"] == "PASS")

    lines = [
        "# Day 14 - OpsPilot LangGraph Agent: 10 Test Conversations",
        "",
        f"Model: `{MODEL_NAME}` | Tools: `rag_search`, `ticket_lookup`, `calculator`, `create_ticket` (human-approval gated) | Score: **{pass_count}/10 PASS**",
        "",
        "## Summary Table",
        "",
        "| # | Scenario | Tools Called | Interrupt | Decision | Status |",
        "| -: | :--- | :--- | :---: | :---: | :---: |",
    ]

    for r in results:
        tools_str = ", ".join(r["tools"]) if r["tools"] else "none"
        lines.append(
            f"| {r['id']} | {r['name']} | `{tools_str}` | {'Yes' if r['interrupted'] else 'No'} | {r['decision']} | **{r['status']}** |"
        )

    lines.append("")
    lines.append("## Detailed Traces")
    lines.append("")

    for r in results:
        lines.append(f"### Test {r['id']:02d}: {r['name']} ({r['status']})")
        for idx, q in enumerate(r["turns"], 1):
            lines.append(f"- **Turn {idx} Prompt:** {q}")
        lines.append(f"- **Expected:** {r['expectation']}")
        lines.append(f"- **Final Answer:** {r['answer'].replace(chr(10), ' ')}")
        lines.append("")
        lines.append("```text")
        lines.extend(r["trace"])
        lines.append("```")
        lines.append("")

    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nCompleted {pass_count}/10 tests. Saved report to {OUT_MD}")


if __name__ == "__main__":
    main()

import ast
from functools import lru_cache
import operator

from langchain_core.tools import tool

from day9_retrieval.retriever import HybridRetriever
from day10_rag.pii import mask_pii

# Sample OpsPilot hospital biomedical/operations ticket store
TICKETS: dict[str, dict[str, str]] = {
    "TKT-101": {
        "ticket_id": "TKT-101",
        "equipment": "PB-980 ICU Ventilator",
        "location": "ICU Bed 2",
        "issue": "Inspiratory valve pressure alarm during self-test",
        "priority": "Tier-1 Critical",
        "status": "In Progress",
        "assigned_to": "Rohan Nair (Biomedical Eng.)",
    },
    "TKT-102": {
        "ticket_id": "TKT-102",
        "equipment": "ZOLL-R3 Defibrillator",
        "location": "Emergency Bay 1",
        "issue": "Displaying ERR-BAT-09 battery fault",
        "priority": "Tier-1 Critical",
        "status": "Open",
        "assigned_to": "Ananya Rao (Biomedical Eng.)",
    },
    "TKT-103": {
        "ticket_id": "TKT-103",
        "equipment": "TUTT-3870 Steam Autoclave",
        "location": "CSSD Sterilization Room",
        "issue": "Cycle aborted with error E-14",
        "priority": "Tier-2 High",
        "status": "Quarantined / Awaiting Technician",
        "assigned_to": "Karthik Shetty (Facility Ops)",
    },
    "TKT-104": {
        "ticket_id": "TKT-104",
        "equipment": "BBR-400 Blood Bank Refrigerator",
        "location": "Blood Bank Wing A",
        "issue": "Scheduled 6-month temperature sensor recalibration",
        "priority": "Tier-3 Routine",
        "status": "Completed",
        "assigned_to": "Meera Kulkarni (QA Biomed)",
    },
}

_SAFE_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_SAFE_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _eval_ast(node: ast.AST) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_BIN_OPS:
        left = _eval_ast(node.left)
        right = _eval_ast(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("Exponent too large.")
        return _SAFE_BIN_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_UNARY_OPS:
        return _SAFE_UNARY_OPS[type(node.op)](_eval_ast(node.operand))
    raise ValueError("Unsupported mathematical expression.")


@lru_cache(maxsize=1)
def _get_retriever() -> HybridRetriever:
    return HybridRetriever(load_reranker=True)


@tool
def rag_search(query: str) -> str:
    """Search CareVoice hospital manuals (OPD policy, biomedical equipment SOPs, billing & TPA guide).
    Use this for hospital hours, fees, room tariffs, SLA procedures, and equipment error codes.
    """
    masked_q = mask_pii(query).masked_text
    retriever = _get_retriever()
    raw_hits = retriever.search_hybrid_rerank(masked_q, fetch_k=20, final_k=3)

    if not raw_hits or raw_hits[0].score < 0.0:
        return "NO_RELEVANT_DOCUMENTS_FOUND"

    # Keep Day 11 winning pruning rule (top_k=3, secondary cutoff >= 0.5)
    hits = [raw_hits[0]] + [h for h in raw_hits[1:] if h.score >= 0.5]
    lines = [
        f"[{h.source}, page {h.page}] (score={h.score:.2f}) {h.section}: {h.content}"
        for h in hits
    ]
    return "\n\n".join(lines)


@tool
def ticket_lookup(ticket_id: str) -> str:
    """Look up an OpsPilot hospital maintenance ticket by ID (e.g., 'TKT-101'), keyword, or 'ALL'."""
    key = ticket_id.strip().upper()

    if key in {"ALL", "OPEN"}:
        matches = [
            t for t in TICKETS.values()
            if key == "ALL" or t["status"].lower() != "completed"
        ]
        return "\n".join(
            f"{t['ticket_id']} | {t['equipment']} | {t['priority']} | {t['status']} | {t['issue']} (Assigned: {t['assigned_to']})"
            for t in matches
        )

    if key in TICKETS:
        t = TICKETS[key]
        return (
            f"Ticket {t['ticket_id']}: Equipment={t['equipment']}, Location={t['location']}, "
            f"Issue={t['issue']}, Priority={t['priority']}, Status={t['status']}, "
            f"Assigned={t['assigned_to']}"
        )

    # Fallback: match by equipment code or keyword
    lower_q = ticket_id.strip().lower()
    fuzzy = [
        t for t in TICKETS.values()
        if lower_q in t["equipment"].lower() or lower_q in t["issue"].lower()
    ]
    if fuzzy:
        return "\n".join(
            f"Ticket {t['ticket_id']}: Equipment={t['equipment']}, Issue={t['issue']}, "
            f"Priority={t['priority']}, Status={t['status']}, Assigned={t['assigned_to']}"
            for t in fuzzy
        )

    return f"TICKET_NOT_FOUND: No maintenance ticket matches '{ticket_id}'."


@tool
def calculator(expression: str) -> str:
    """Safely evaluate arithmetic expressions like '3 * 7500 + 2 * 14000' for hospital tariffs, bills, or fees."""
    cleaned = expression.replace(",", "").replace("Rs.", "").replace("₹", "").strip()
    try:
        tree = ast.parse(cleaned, mode="eval")
        result = _eval_ast(tree.body)
        if result.is_integer():
            return str(int(result))
        return f"{result:.2f}"
    except Exception as exc:
        return f"CALCULATION_ERROR: {exc}"


@tool
def create_ticket(equipment: str, issue: str, priority: str = "Tier-1 Critical") -> str:
    """Create a new OpsPilot hospital maintenance ticket. Requires human approval before execution."""
    next_id = f"TKT-{101 + len(TICKETS)}"
    record = {
        "ticket_id": next_id,
        "equipment": equipment.strip(),
        "location": "Reported via OpsPilot Agent",
        "issue": issue.strip(),
        "priority": priority.strip(),
        "status": "Open (Human Approved)",
        "assigned_to": "On-Duty Biomedical Engineer",
    }
    TICKETS[next_id] = record
    return (
        f"TICKET_CREATED: {next_id} | Equipment={record['equipment']} | "
        f"Priority={record['priority']} | Issue={record['issue']} | Status={record['status']}"
    )


ALL_TOOLS = [rag_search, ticket_lookup, calculator, create_ticket]

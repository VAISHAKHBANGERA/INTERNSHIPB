from contextlib import redirect_stdout
from datetime import datetime, timezone
from functools import lru_cache
import json
import logging
from pathlib import Path
import sys
from typing import Literal

# Compatible with both MCP Python SDK v2 (MCPServer) and v1 (FastMCP)
try:
    from mcp.server import MCPServer as _MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as _MCPServer  # type: ignore

from day10_rag.pii import mask_pii

# CRITICAL for MCP stdio servers: NEVER print to stdout (stdout carries JSON-RPC frames)
logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | mcp_server | %(message)s",
)
logger = logging.getLogger("carevoice.mcp")

TICKETS_FILE = Path(__file__).parent / "tickets.json"

DEFAULT_TICKETS = [
    {
        "ticket_id": "TKT-201",
        "equipment": "PB-980 ICU Ventilator",
        "location": "ICU Bed 2",
        "issue": "Inspiratory valve pressure alarm during morning self-test",
        "priority": "Tier-1 Critical",
        "status": "Open",
        "created_at": "2026-12-14T08:30:00Z",
    },
    {
        "ticket_id": "TKT-202",
        "equipment": "ZOLL-R3 Defibrillator",
        "location": "Emergency Bay 1",
        "issue": "Displaying ERR-BAT-09 battery pack fault",
        "priority": "Tier-1 Critical",
        "status": "In Progress",
        "created_at": "2026-12-14T09:15:00Z",
    },
]

mcp = _MCPServer("carevoice-opspilot-mcp")


def _load_tickets() -> list[dict]:
    if not TICKETS_FILE.exists():
        TICKETS_FILE.write_text(json.dumps(DEFAULT_TICKETS, indent=2), encoding="utf-8")
        return list(DEFAULT_TICKETS)
    return json.loads(TICKETS_FILE.read_text(encoding="utf-8"))


def _save_tickets(tickets: list[dict]) -> None:
    TICKETS_FILE.write_text(json.dumps(tickets, indent=2), encoding="utf-8")


@lru_cache(maxsize=1)
def _get_retriever():
    # Lazy import + redirect model-loading stdout noise to stderr so MCP stdio starts fast and stays clean
    with redirect_stdout(sys.stderr):
        from day9_retrieval.retriever import HybridRetriever

        return HybridRetriever(load_reranker=True)


@mcp.tool()
def search_manuals(
    query: str,
    top_k: int = 3,
    source_filter: str | None = None,
) -> str:
    """Search CareVoice hospital manuals (OPD policy, biomedical equipment SOPs, and billing/TPA guide).

    Use this read-only tool whenever you need verified hospital policies, appointment/cancellation fees,
    room tariffs, TPA billing rules, or biomedical equipment troubleshooting/SLA procedures (e.g., PB-980,
    ZOLL-R3 ERR-BAT-09, TUTT-3870 E-14, BBR-400).

    Args:
        query: Natural-language question or equipment error code (English or Tamil). Patient PII is auto-masked.
        top_k: Maximum number of reranked policy chunks to return (clamped to 1..5; default 3).
        source_filter: Optional exact PDF filename to narrow search (e.g., 'carevoice_opd_policy.pdf').

    Returns:
        Grounded manual excerpts formatted with [source, page X] citations and relevance scores,
        or NO_RELEVANT_DOCUMENTS_FOUND if nothing matches.
    """
    cleaned_query = query.strip()
    if len(cleaned_query) < 2:
        return "ERROR: query must be at least 2 characters long."

    k = max(1, min(int(top_k), 5))
    masked_q = mask_pii(cleaned_query).masked_text

    try:
        retriever = _get_retriever()
        with redirect_stdout(sys.stderr):
            hits = retriever.search_hybrid_rerank(
                masked_q,
                fetch_k=20,
                final_k=k,
                source_filter=source_filter,
            )
    except Exception as exc:
        logger.exception("search_manuals retrieval failed: %s", exc)
        return (
            f"RETRIEVAL_UNAVAILABLE: Could not query pgvector ({exc}). "
            "Ensure Docker container 'day7-pgvector' is running."
        )

    if not hits or hits[0].score < 0.0:
        return "NO_RELEVANT_DOCUMENTS_FOUND"

    # Apply Day 11 winning context pruning: keep top hit + secondary chunks with score >= 0.5
    pruned = [hits[0]] + [h for h in hits[1:] if h.score >= 0.5]
    formatted = [
        f"[{h.source}, page {h.page}] (score={h.score:.2f}) {h.section}: {h.content}"
        for h in pruned
    ]
    return "\n\n".join(formatted)


@mcp.tool()
def create_service_ticket(
    equipment: str,
    location: str,
    issue: str,
    priority: Literal["Tier-1 Critical", "Tier-2 High", "Tier-3 Routine"] = "Tier-2 High",
    reported_by: str = "OpsPilot Staff",
) -> str:
    """Create and persist a new OpsPilot hospital biomedical/facility service ticket.

    Use this write tool ONLY when the user explicitly requests logging, opening, or escalating a
    maintenance or equipment repair ticket. Patient PII in the issue text is automatically masked.

    Args:
        equipment: Exact equipment name or model ID (e.g., 'ZOLL-R3 Defibrillator', 'PB-980 ICU Ventilator').
        location: Ward, bay, or room where the device is located (e.g., 'Emergency Bay 2', 'ICU Bed 4').
        issue: Concise symptom or error code observed (e.g., 'Showing ERR-BAT-09 battery fault').
        priority: Urgency tier — must be 'Tier-1 Critical' (life-support failure), 'Tier-2 High', or 'Tier-3 Routine'.
        reported_by: Name or role of the reporting staff member (default 'OpsPilot Staff').

    Returns:
        JSON string containing the newly created ticket record including its generated ticket_id (e.g., TKT-203).
    """
    eq = equipment.strip()
    loc = location.strip()
    iss = mask_pii(issue.strip()).masked_text

    if not eq or not loc or len(iss) < 5:
        return json.dumps(
            {
                "status": "error",
                "message": "equipment, location, and a descriptive issue (>= 5 chars) are required.",
            }
        )

    tickets = _load_tickets()
    next_num = 201 + len(tickets)
    ticket_id = f"TKT-{next_num}"

    record = {
        "ticket_id": ticket_id,
        "equipment": eq,
        "location": loc,
        "issue": iss,
        "priority": priority,
        "reported_by": reported_by.strip() or "OpsPilot Staff",
        "status": "Open",
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    tickets.append(record)
    _save_tickets(tickets)
    logger.info("Created service ticket %s (%s | %s)", ticket_id, eq, priority)
    return json.dumps({"status": "created", "ticket": record}, indent=2)


@mcp.resource("hospital://tickets/open")
def list_open_tickets_resource() -> str:
    """Read-only JSON snapshot of all current OpsPilot hospital service tickets."""
    tickets = _load_tickets()
    return json.dumps({"count": len(tickets), "tickets": tickets}, indent=2)


if __name__ == "__main__":
    logger.info("Starting CareVoice OpsPilot MCP server over stdio...")
    mcp.run()

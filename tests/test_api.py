from collections.abc import Generator
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from app.main import app, get_feedback_log_path, get_rag_service
from day11_evals.traced_rag import TracedRAGResult

TEST_API_KEY = "unit-test-secret-key"


class FakeRAGService:
    """Deterministic stub so API tests run in under 2s without Docker, HuggingFace, or Groq."""

    def ask(self, raw_query: str, source_filter: str | None = None) -> TracedRAGResult:
        if "world cup" in raw_query.lower():
            return TracedRAGResult(
                question=raw_query,
                masked_query=raw_query,
                answer="I don't know based on the available hospital documents.",
                contexts=[],
                top_score=-3.42,
                refused=True,
                latency_ms=14.2,
                prompt_tokens=0,
                completion_tokens=0,
            )

        return TracedRAGResult(
            question=raw_query,
            masked_query=raw_query,
            answer="Canceling 1 to 4 hours before the slot incurs a Rs. 150 admin fee [carevoice_opd_policy.pdf, page 1].",
            contexts=[
                "[carevoice_opd_policy.pdf, page 1] 3. Cancellation Fee Schedule: Canceling 1 to 4 hours incurs Rs. 150."
            ],
            top_score=9.84,
            refused=False,
            latency_ms=125.5,
            prompt_tokens=430,
            completion_tokens=28,
        )

    def flush(self) -> None:
        pass


@pytest.fixture()
def client(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("CAREVOICE_API_KEY", TEST_API_KEY)
    temp_feedback = tmp_path / "feedback_test.jsonl"
    app.dependency_overrides[get_rag_service] = lambda: FakeRAGService()
    app.dependency_overrides[get_feedback_log_path] = lambda: temp_feedback
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_health_ok_without_api_key(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert "X-Request-ID" in resp.headers


def test_openapi_docs_accessible(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    assert "/health" in paths
    assert "/ask" in paths
    assert "/feedback" in paths


def test_ask_rejects_missing_and_invalid_api_key(client: TestClient) -> None:
    payload = {"question": "What is the cancellation fee?"}
    assert client.post("/ask", json=payload).status_code == 401
    assert client.post("/ask", json=payload, headers={"X-API-Key": "wrong"}).status_code == 401


def test_ask_returns_grounded_answer_with_citations(client: TestClient) -> None:
    resp = client.post(
        "/ask",
        json={"question": "What fee do I pay if I cancel 2 hours early?"},
        headers={"X-API-Key": TEST_API_KEY},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["refused"] is False
    assert "150" in data["answer"]
    assert data["citations"] == ["[carevoice_opd_policy.pdf, page 1]"]


def test_ask_handles_refusal_and_validation_error(client: TestClient) -> None:
    refusal = client.post(
        "/ask",
        json={"question": "Who won the 2024 T20 World Cup?"},
        headers={"X-API-Key": TEST_API_KEY},
    )
    assert refusal.status_code == 200
    assert refusal.json()["refused"] is True
    assert refusal.json()["citations"] == []

    bad = client.post("/ask", json={"question": "hi"}, headers={"X-API-Key": TEST_API_KEY})
    assert bad.status_code == 422


def test_ask_streams_sse_tokens_and_citations(client: TestClient) -> None:
    resp = client.post(
        "/ask?stream=true",
        json={"question": "What fee do I pay if I cancel 2 hours early?"},
        headers={"X-API-Key": TEST_API_KEY},
    )
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers["content-type"]
    body = resp.text
    assert "event: status" in body
    assert "event: token" in body
    assert "event: metadata" in body
    assert "carevoice_opd_policy.pdf" in body
    assert "event: done" in body


def test_feedback_persists_thumbs_up_and_lists_entries(client: TestClient) -> None:
    post_resp = client.post(
        "/feedback",
        json={
            "message_id": "msg-abc123",
            "question": "What is the cancellation fee?",
            "answer": "Rs. 150 [carevoice_opd_policy.pdf, page 1].",
            "rating": "up",
            "citations": ["[carevoice_opd_policy.pdf, page 1]"],
        },
        headers={"X-API-Key": TEST_API_KEY},
    )
    assert post_resp.status_code == 200
    assert post_resp.json()["status"] == "saved"
    assert post_resp.json()["total_logged"] == 1

    get_resp = client.get("/feedback", headers={"X-API-Key": TEST_API_KEY})
    assert get_resp.status_code == 200
    assert get_resp.json()["count"] == 1
    assert get_resp.json()["items"][0]["rating"] == "up"


def test_ask_logs_cost_and_metrics_endpoint_works(client: TestClient) -> None:
    ask_resp = client.post(
        "/ask",
        json={"question": "What fee do I pay if I cancel 2 hours early?"},
        headers={"X-API-Key": TEST_API_KEY},
    )
    assert ask_resp.status_code == 200
    assert ask_resp.json()["cost_usd"] > 0

    metrics = client.get("/metrics/cost", headers={"X-API-Key": TEST_API_KEY})
    assert metrics.status_code == 200
    body = metrics.json()
    assert body["total_requests"] >= 1
    assert body["total_cost_usd"] > 0

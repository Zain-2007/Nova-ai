"""Exercise local grounding and provider fallback using the real corpus."""

import csv
from pathlib import Path

import httpx
import pytest

from backend.app.agent import Agent
from backend.app.models import Models, redact
from backend.app.tools import calc

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def agent():
    with (ROOT / "data" / "knowledge.csv").open(encoding="utf-8", newline="") as stream:
        return Agent(list(csv.DictReader(stream)), enable_models=False, use_dense=False)


@pytest.mark.parametrize(("query", "reference", "contains"), [
    ("What is the tution fee for BS CS?", "NOVA-0041", "125,000"),
    ("BS CS ki fees kitni hai?", "NOVA-0041", "125,000"),
    ("بی ایس کمپیوٹر سائنس کی سمسٹر فیس کیا ہے؟", "NOVA-0041", "125,000"),
    ("My attendance is 12 out of 16 classes", "NOVA-0003", "75%"),
    ("I withdrew on day 14 and paid tuition of 125000. What refund?", "NOVA-0004", "100,000"),
    ("What's the GPA for 3 credits at 4 and 2 credits at 3?", "NOVA-0002", "3.60"),
    ("What is the library fine for a book 7 days late?", "NOVA-0005", "175"),
])
def test_grounded_lookup_and_tools(agent, query, reference, contains):
    result = agent.answer(query)
    assert result["status"] == "answered"
    assert contains in result["answer"]
    assert reference in {item["id"] for item in result["citations"]}


def test_context_and_multiple_requests(agent):
    result = agent.answer("And its degree duration?", history=[
        {"role": "user", "content": "What is the BS Computer Science tuition?"},
        {"role": "assistant", "content": "PKR 125,000."},
        {"role": "user", "content": "And its first semester?"},
    ])
    assert "NOVA-0045" in {item["id"] for item in result["citations"]}
    result = agent.answer("What is BS CS tuition? What is the minimum attendance requirement?")
    assert {item["id"] for item in result["citations"]} == {"NOVA-0041", "NOVA-0003"}


def test_uncertain_requests_and_arithmetic(agent):
    assert agent.answer("Can I park a helicopter on campus?")["status"] == "unsupported"
    assert agent.answer("How much is the fee in my case?")["status"] == "clarification"
    assert agent.answer("Calculate 5 * (3 + 4)")["answer"].endswith("35")
    with pytest.raises(ValueError):
        calc("9 ** 400")


def test_model_discovery_and_outage(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-fixture")
    monkeypatch.setenv("NOVA_LOCAL_MODEL", "0")
    service = Models()
    selected = []

    def provider(req):
        assert req.headers["x-goog-api-key"] == "test-fixture"
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"models": [
                {"name": "models/gemini-1.0-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-2.0-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-9.0-flash-image", "supportedGenerationMethods": ["generateContent"]},
            ]})
        selected.append(req.url.path)
        return httpx.Response(503)

    service.client.close()
    service.client = httpx.Client(transport=httpx.MockTransport(provider))
    assert service.generate("Answer in JSON", {"question": "Hello"}) == ({}, None)
    assert "gemini-2.0-flash" in selected[0]
    assert service.discover() == []
    assert redact("Send test@example.test on 2027-01-18") == "Send [redacted] on 2027-01-18"


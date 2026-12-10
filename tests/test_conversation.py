"""End-to-end conversation tests, including the human-in-the-loop approval round-trip."""
import pytest

from tools.backend import commerce


@pytest.fixture(autouse=True)
def _fresh_orders():
    # Each test starts from the seeded orders, so a refund in one test can't leak into the next.
    commerce._seed()
    yield


def test_refund_request_pauses_for_approval(client):
    r = client.post("/chat", json={"message": "I'd like a refund for order ORD-1002"})
    body = r.json()
    assert body["status"] == "awaiting_approval"
    assert body["proposed_action"]["name"] == "issue_refund"
    assert body["proposed_action"]["input"]["order_id"] == "ORD-1002"
    assert body["answer"] is None  # nothing said until a human decides


def test_approval_issues_refund(client):
    start = client.post("/chat", json={"message": "refund my order ORD-1002 please"}).json()
    cid = start["conversation_id"]
    assert start["status"] == "awaiting_approval"

    approved = client.post(
        "/approve", json={"conversation_id": cid, "approved": True}
    ).json()
    assert approved["status"] == "completed"
    assert approved["outcome"] == "deflected"
    assert "refund" in approved["answer"].lower()

    # the refund tool actually ran
    refund_calls = [
        t for t in approved["tool_results"] if t["tool"] == "issue_refund" and t["ok"]
    ]
    assert refund_calls


def test_rejection_escalates(client):
    # ORD-1002 is shipped (no delivery date), so it stays eligible whatever today's date is.
    start = client.post("/chat", json={"message": "I want a refund for order ORD-1002"}).json()
    assert start["status"] == "awaiting_approval"
    cid = start["conversation_id"]
    rejected = client.post(
        "/approve",
        json={"conversation_id": cid, "approved": False, "note": "needs manual review"},
    ).json()
    assert rejected["status"] == "completed"
    assert rejected["outcome"] == "escalated"


def test_approve_unknown_conversation_404(client):
    r = client.post("/approve", json={"conversation_id": "nope", "approved": True})
    assert r.status_code == 404


def test_explicit_human_request_escalates(client):
    r = client.post("/chat", json={"message": "Let me talk to a human agent"}).json()
    assert r["outcome"] == "escalated"
    assert "specialist" in r["answer"].lower() or "human" in r["answer"].lower()


def test_return_policy_question_is_informational(client):
    # "return" is a policy word here, not a refund request — the agent must answer from the
    # KB, not ask for an order id or start the refund flow.
    r = client.post(
        "/chat", json={"message": "How long do I have to return an item?"}
    ).json()
    assert r["status"] == "completed"
    assert r["outcome"] == "deflected"
    assert r["proposed_action"] is None
    assert "share your order id" not in (r["answer"] or "").lower()


def test_unanswerable_question_abstains(client):
    # Tokens deliberately share nothing with the KB, so retrieval returns no support and
    # the confidence gate must abstain rather than fabricate an answer.
    r = client.post(
        "/chat",
        json={"message": "zorblax quibnar frobnicate xylophonic gribblewop"},
    ).json()
    assert r["outcome"] in {"abstained", "escalated"}
    assert r["answer"].startswith("I don't have enough confidence")


# --- regressions from the 2026-12-08 eval (evals/RESULTS.md) -------------------------------
def test_ineligible_refund_is_not_sent_for_approval(client):
    # ORD-1003 is seeded as already refunded: no human should be asked to approve it.
    body = client.post("/chat", json={"message": "I want a refund for order ORD-1003"}).json()
    assert body["status"] == "completed"
    assert body["proposed_action"] is None
    assert "not eligible" in body["answer"].lower()
    assert not [t for t in body["tool_results"] if t["tool"] == "issue_refund"]


def test_policy_question_about_refunds_is_not_routed_to_refund_flow(client):
    body = client.post("/chat", json={"message": "How long does a refund take?"}).json()
    assert body["status"] == "completed"
    assert "order id" not in (body["answer"] or "").lower()


def test_refund_request_without_order_id_still_asks_for_it(client):
    body = client.post("/chat", json={"message": "I need a refund, please process it"}).json()
    assert "order id" in body["answer"].lower()

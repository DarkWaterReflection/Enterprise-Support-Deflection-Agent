def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["vector_count"] > 0


def test_chat_informational_deflects(client):
    r = client.post("/chat", json={"message": "How long do I have to return an item?"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "completed"
    assert body["answer"]
    assert body["outcome"] in {"deflected", "abstained"}
    assert "confidence" in body


def test_chat_validation_rejects_empty(client):
    r = client.post("/chat", json={"message": "   "})
    assert r.status_code == 422


def test_ingest_adds_documents(client):
    r = client.post(
        "/ingest",
        json={"documents": [{"text": "# FAQ\n\nWe are open 24/7.", "title": "FAQ"}]},
    )
    assert r.status_code == 200
    assert r.json()["chunks"] >= 1


def test_metrics_and_roi(client):
    client.post("/chat", json={"message": "What are the shipping times?"})
    assert client.get("/metrics").status_code == 200
    roi = client.get("/metrics/roi").json()
    assert roi["tickets_automated_per_month"] >= 0
    assert "net_savings_usd_per_month" in roi


def test_prometheus_exposition(client):
    r = client.get("/metrics/prometheus")
    assert r.status_code == 200
    assert "sda_conversations_total" in r.text or "sda_chat_latency" in r.text


def test_conversation_timeline(client):
    chat = client.post("/chat", json={"message": "How do I reset my password?"}).json()
    cid = chat["conversation_id"]
    conv = client.get(f"/conversation/{cid}").json()
    assert conv["id"] == cid
    event_types = {e["type"] for e in conv["events"]}
    assert "retrieval" in event_types
    assert "confidence" in event_types


def test_workflow_diagram(client):
    r = client.get("/workflow")
    assert r.status_code == 200
    assert "human_approval" in r.text

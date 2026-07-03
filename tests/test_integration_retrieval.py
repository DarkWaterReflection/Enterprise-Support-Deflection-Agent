from retrieval.retriever import retrieve


def test_retrieves_relevant_chunk():
    out = retrieve("how long do I have to return an item")
    assert out.chunks
    joined = " ".join(c.text.lower() for c in out.chunks)
    assert "return" in joined or "refund" in joined


def test_retrieval_reports_latency_and_scores():
    out = retrieve("shipping time")
    assert out.latency_ms >= 0
    assert out.top_score >= out.mean_score >= 0

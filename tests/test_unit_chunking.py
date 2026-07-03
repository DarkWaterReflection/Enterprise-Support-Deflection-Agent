from retrieval.chunking import chunk_document, count_tokens


def test_chunks_respect_token_bound():
    text = "# Heading\n\n" + ("word " * 2000)
    chunks = chunk_document(text, {"title": "T"}, max_tokens=500, overlap=50)
    assert len(chunks) > 1
    assert all(count_tokens(c.text) <= 520 for c in chunks)  # small decode slack


def test_section_metadata_tracks_headings():
    text = "# Top\n\nintro\n\n## Sub\n\ndetail here"
    chunks = chunk_document(text, {"title": "Top"})
    sections = {c.metadata["section"] for c in chunks}
    assert "Sub" in sections or "Top" in sections


def test_short_doc_single_chunk():
    chunks = chunk_document("just a sentence", {"title": "x"})
    assert len(chunks) == 1

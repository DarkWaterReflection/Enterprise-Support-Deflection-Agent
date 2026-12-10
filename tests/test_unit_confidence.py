from retrieval.confidence import assess_confidence


def test_abstains_with_no_chunks():
    a = assess_confidence(top_score=0.0, mean_score=0.0, n_relevant_chunks=0)
    assert not a.should_answer
    assert a.reason == "no_relevant_chunks"


def test_high_signal_answers():
    a = assess_confidence(
        top_score=0.9, mean_score=0.8, n_relevant_chunks=3, llm_self_score=0.9
    )
    assert a.should_answer
    assert a.reason == "confident"


def test_llm_low_confidence_blocks_answer():
    # Strong retrieval but the model itself is unsure -> should not answer.
    a = assess_confidence(
        top_score=0.9, mean_score=0.8, n_relevant_chunks=3, llm_self_score=0.05
    )
    assert a.llm_component < 0.1
    assert a.score < 0.9


def test_model_doubt_vetoes_strong_retrieval():
    # Regression (eval U02): similar-looking text must not outvote the model saying "not supported".
    a = assess_confidence(
        top_score=0.95, mean_score=0.9, n_relevant_chunks=5, llm_self_score=0.1
    )
    assert not a.should_answer
    assert a.reason == "model_not_confident"

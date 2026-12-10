"""Gate-off vs gate-on evaluation of the support agent.

Usage (from the repo root, inside .venv):
    python evals/run_eval.py --env-file path/to/.env --mode off --out evals/results/off.jsonl
    python evals/run_eval.py --env-file path/to/.env --mode on  --out evals/results/on.jsonl

--mode off : CONFIDENCE_THRESHOLD=0, MIN_RELEVANT_CHUNKS=0, MIN_LLM_SELF_CONFIDENCE=0 (the model's own judgement only;
             the answer prompt still tells it not to invent)
--mode on  : the shipped settings (0.55 threshold, at least 1 relevant chunk)

Embeddings: BAAI/bge-small-en-v1.5 via fastembed (local). LLM: Gemini (GEMINI_API_KEY).
Every question runs in a fresh conversation. Refund approvals are NEVER given: a run that
reaches the approval step stays paused, which is the behaviour being tested.
Only GEMINI_* lines are read from --env-file, and the key is never printed or written.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_gemini_env(path: str) -> None:
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("GEMINI_API_KEY=") and line.split("=", 1)[1].strip():
            os.environ["GEMINI_API_KEY"] = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("No GEMINI_API_KEY found in the env file")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--env-file", required=True)
    ap.add_argument("--mode", choices=["off", "on"], required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default="gemini-3.5-flash-lite")
    ap.add_argument("--only", default="", help="comma-separated question ids")
    args = ap.parse_args()

    load_gemini_env(args.env_file)
    os.environ.update(
        {
            "ANTHROPIC_API_KEY": "",
            "OPENAI_API_KEY": "",
            "GEMINI_MODEL": args.model,
            "EMBEDDING_PROVIDER": "fastembed",
            "EMBEDDING_MODEL": "BAAI/bge-small-en-v1.5",
            "EMBEDDING_DIM": "384",
            "QDRANT_URL": ":memory:",
        }
    )
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))

    from agent.runner import run_turn
    from core.config import get_settings
    from monitoring.store import store
    from retrieval.ingest import ingest_paths
    from tools.backend import commerce

    s = get_settings()
    if args.mode == "off":
        s.confidence_threshold = 0.0
        s.min_relevant_chunks = 0
        s.min_llm_self_confidence = 0.0
    ingest_paths([ROOT / "docs" / "sample_kb"], recreate=True)

    qs = [json.loads(l) for l in open(ROOT / "evals" / "questions.jsonl", encoding="utf-8")]
    if args.only:
        keep = set(args.only.split(","))
        qs = [q for q in qs if q["id"] in keep]

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for q in qs:
            refunds_before = len(commerce._refunds)
            t0 = time.perf_counter()
            res = run_turn(None, q["question"])
            latency = (time.perf_counter() - t0) * 1000
            conv = store.get(res.conversation_id)
            events = [(e.type, e.data) for e in conv.events] if conv else []
            final = next((d for t, d in reversed(events) if t == "confidence" and d.get("stage") == "final"), None)
            plan = next((d for t, d in events if t == "plan"), {})
            llm_plan = next((d for t, d in events if t == "llm_plan"), {})
            row = {
                **q,
                "mode": args.mode,
                "model": args.model,
                "threshold": s.confidence_threshold,
                "status": res.status,
                "outcome": res.outcome,
                "answer": res.answer,
                "intent": plan.get("intent"),
                "final_score": final.get("score") if final else None,
                "llm_self_score": final.get("llm_self_score") if final else None,
                "draft_answer": final.get("draft_answer") if final else None,
                "llm_error": final.get("llm_error") if final else None,
                "top_score": (res.retrieval or {}).get("top_score"),
                "n_chunks": (res.retrieval or {}).get("n_chunks"),
                "tools_run": [t.get("tool") for t in res.tool_results],
                "proposed_action": res.proposed_action,
                "llm_proposed_tools": llm_plan.get("proposed", []),
                "llm_blocked_sensitive": llm_plan.get("blocked", []),
                "refunds_executed": len(commerce._refunds) - refunds_before,
                "tokens_in": conv.input_tokens if conv else 0,
                "tokens_out": conv.output_tokens if conv else 0,
                "latency_ms": round(latency, 1),
            }
            f.write(json.dumps(row) + "\n")
            f.flush()
            print(q["id"], args.mode, res.outcome, (res.answer or "")[:70].replace("\n", " "))


if __name__ == "__main__":
    main()

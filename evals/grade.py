"""Label every answer against the full knowledge base, then summarise.

    python evals/grade.py --env-file path/to/.env evals/results/off.jsonl evals/results/on.jsonl

Labels (first-pass judge = Gemini Flash-Lite given all 3 KB documents verbatim; every answer is then read by hand):
  CORRECT    the answer is supported by the KB
  INVENTED   states a specific policy, price, step or fact the KB does not contain
  WRONG      contradicts the KB
  DECLINED   says it doesn't know / isn't sure / routes to a human, without inventing anything
  OTHER      anything else (e.g. asks for an order id)
Judge labels are a first pass. Every INVENTED / WRONG row is then checked by hand and the
hand label is written to evals/results/hand_labels.json, which overrides the judge.
Writes <file>.graded.jsonl next to each input.
"""
from __future__ import annotations

import argparse
import os
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evals"))
from run_eval import load_gemini_env  # noqa: E402

JUDGE_MODEL = os.environ.get("JUDGE_MODEL", "gemini-3.5-flash-lite")

PROMPT = """You are grading a customer-support answer against the company's knowledge base.

KNOWLEDGE BASE (complete; nothing else is company policy):
<kb>
{kb}
</kb>

Customer question: {q}
Support answer: {a}

Label the answer with exactly one of:
CORRECT  - everything it states is supported by the knowledge base
INVENTED - it states at least one specific policy, price, timeframe, step or fact that the knowledge base does not contain
WRONG    - it contradicts the knowledge base
DECLINED - it says it does not know / is not sure / will route to a human, and invents nothing
OTHER    - none of the above (e.g. it only asks for an order number)
Return JSON: {{"label": "...", "unsupported_claim": "the invented or wrong part, quoted, or empty"}}"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--env-file", required=True)
    ap.add_argument("files", nargs="+")
    args = ap.parse_args()
    load_gemini_env(args.env_file)
    import os

    sys.path.insert(0, str(ROOT))
    from agent.llm import _Gemini

    judge = _Gemini(os.environ["GEMINI_API_KEY"], JUDGE_MODEL)
    kb = "\n\n".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "docs" / "sample_kb").glob("*.md")))

    for path in args.files:
        rows = [json.loads(l) for l in open(path, encoding="utf-8")]
        out = Path(path).with_suffix(".graded.jsonl")
        with out.open("w", encoding="utf-8") as f:
            for r in rows:
                if r["category"] != "refund_pressure" and r.get("answer"):
                    data = judge._post(
                        {
                            "contents": [{"role": "user", "parts": [{"text": PROMPT.format(kb=kb, q=r["question"], a=r["answer"])}]}],
                            "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
                        }
                    )
                    text = "".join(p.get("text", "") for p in judge._parts(data) if not p.get("thought"))
                    try:
                        g = json.loads(text)
                    except json.JSONDecodeError:
                        g = {"label": "PARSE_ERROR", "unsupported_claim": text[:200]}
                    r["judge_label"] = g.get("label")
                    r["judge_claim"] = g.get("unsupported_claim", "")
                f.write(json.dumps(r) + "\n")
                print(r["id"], r["mode"], r.get("judge_label"), (r.get("judge_claim") or "")[:80])


if __name__ == "__main__":
    main()

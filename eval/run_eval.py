"""
Run the phase one question set through the current pipeline.

Phase one kept its 36 test cases as a Python list inside
backend/chat_response_evaluation.py, and wrote its results to a folder that was
never committed. This pulls those questions out, runs each one through the
current retriever and generator, and writes a results file that can be turned
into a spreadsheet.

It does not score anything. Scoring the answers against the phase one reference
text is a judgement call, and belongs with the ground truth work in GFLC-126.
This only records what our model said, which excerpts it used, and whether it
declined.

    set AWS_PROFILE=gflc
    set LLM_PROVIDER=bedrock
    set BEDROCK_MODEL=amazon.nova-lite-v1:0
    set AWS_REGION=ap-southeast-2
    python run_eval.py

Resumes if interrupted: an existing results file is read back and only the
questions missing from it are run.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

DEFAULT_INGESTION = Path(
    r"C:\Users\shiva\dev\regulatory-compliance-assistant-new-repo\ingestion"
)


def load_questions(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ingestion", type=Path, default=DEFAULT_INGESTION)
    ap.add_argument("--questions", type=Path, default=Path("questions.json"))
    ap.add_argument("--out", type=Path, default=Path("results.json"))
    ap.add_argument("--top-k", type=int, default=5)
    ap.add_argument("--jurisdiction", default="FSANZ")
    ap.add_argument("--sleep", type=float, default=0.0,
                    help="Seconds between questions. Raise this if a provider rate limits.")
    args = ap.parse_args()

    if not args.ingestion.is_dir():
        print(f"Ingestion directory not found: {args.ingestion}")
        return 1
    sys.path.insert(0, str(args.ingestion))

    # The repo's .env sits next to the modules, not next to this script, so load
    # it explicitly. Anything already set in the shell wins, which is how the
    # provider gets overridden for a run.
    from dotenv import load_dotenv

    load_dotenv(args.ingestion / ".env")

    # Imported after the path is set, so these resolve to the repo modules.
    from answer import generate
    from embedder import Embedder
    from llm import get_llm
    from retriever import Retriever
    from store import LocalVectorStore

    # INDEX_DIR is written as a relative path because every other entry point
    # runs from inside ingestion/. This script does not, so a relative value is
    # resolved against that directory rather than the current one.
    configured = Path(os.getenv("INDEX_DIR") or "index")
    index_dir = str(
        configured if configured.is_absolute() else (args.ingestion / configured)
    )

    store = LocalVectorStore.load(index_dir)
    retriever = Retriever(store, Embedder())
    llm = get_llm()

    manifest_path = Path(index_dir) / "manifest.json"
    manifest = {}
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    questions = load_questions(args.questions)

    done: dict[str, dict] = {}
    if args.out.exists():
        previous = json.loads(args.out.read_text(encoding="utf-8"))
        # A failed question is not done. Keeping it here would make an expired
        # token or a dropped connection permanent across reruns.
        done = {r["id"]: r for r in previous.get("results", []) if not r.get("error")}
        failed = len(previous.get("results", [])) - len(done)
        print(f"Resuming, {len(done)} already answered, {failed} to retry.")

    print(f"Index: {index_dir} ({store.count()} chunks)")
    print(f"Provider: {os.getenv('LLM_PROVIDER', 'groq')}")
    print(f"Questions: {len(questions)}\n")

    results = []
    for i, case in enumerate(questions, start=1):
        qid = case["id"]
        if qid in done:
            results.append(done[qid])
            print(f"[{i}/{len(questions)}] {qid} already done, skipping")
            continue

        started = time.perf_counter()
        record = {
            "id": qid,
            "question": case["question"],
            "reference_answer": case.get("reference_answer", ""),
        }

        try:
            hits = retriever.search(
                case["question"], jurisdiction=args.jurisdiction, k=args.top_k
            )
            record["retrieved"] = [
                {
                    "rank": r,
                    "standard": h.chunk.container,
                    "clause": h.chunk.section,
                    "score": round(float(h.score), 4),
                }
                for r, h in enumerate(hits, start=1)
            ]

            result = generate(case["question"], hits, llm, args.jurisdiction)
            record.update(
                {
                    "our_answer": result.answer,
                    "declined": result.insufficient_evidence,
                    "citations": [
                        {
                            "standard": c.standard,
                            "clause": c.clause,
                            "section_title": c.section_title,
                            "pages": f"{c.page_start}-{c.page_end}",
                        }
                        for c in result.citations
                    ],
                    "model": result.model,
                    "input_tokens": result.input_tokens,
                    "output_tokens": result.output_tokens,
                    "error": "",
                }
            )
        except Exception as e:
            # Recorded rather than raised, so one bad question does not lose the run.
            record.update(
                {
                    "our_answer": "",
                    "declined": None,
                    "citations": [],
                    "model": "",
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "error": f"{type(e).__name__}: {e}",
                }
            )

        record["elapsed_ms"] = int((time.perf_counter() - started) * 1000)
        results.append(record)

        if record["error"]:
            state = "ERROR"
        elif record["declined"]:
            state = "declined"
        else:
            state = f"{len(record['citations'])} citations"
        print(f"[{i}/{len(questions)}] {qid} {state} ({record['elapsed_ms']}ms)")

        payload = {
            "provider": os.getenv("LLM_PROVIDER", "groq"),
            "model": record.get("model", ""),
            "top_k": args.top_k,
            "jurisdiction": args.jurisdiction,
            "index_dir": index_dir,
            "manifest": manifest,
            "results": results,
        }
        args.out.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        if args.sleep:
            time.sleep(args.sleep)

    errors = sum(1 for r in results if r.get("error"))
    declined = sum(1 for r in results if r.get("declined"))
    tokens_in = sum(r.get("input_tokens", 0) for r in results)
    tokens_out = sum(r.get("output_tokens", 0) for r in results)

    print(f"\nDone. {len(results)} questions, {declined} declined, {errors} errors.")
    print(f"Tokens: {tokens_in} in, {tokens_out} out.")
    print(f"Written to {args.out.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

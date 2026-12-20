# Academic final architecture

```mermaid
flowchart TD
    S[Official collectors / archived fixtures] --> N[Normalize and deduplicate]
    N --> DB[(SQLite canonical registry)]
    DB --> V[Validate input]
    V --> T[Timeline: original evidence]
    V --> C[Commercial scope]
    T --> P[Plan missing fields]
    C --> P
    P -->|Research needed| R[Bounded orchestrator: native tools]
    P -->|No model / no gaps| E[Verify proposals]
    R --> E
    E --> Q[Self-critique]
    Q -->|Missing or conflicting timeline| F[One deterministic refinement]
    F --> X[Finish]
    Q -->|Otherwise| X
    X --> O[Reviewable result / local UI]
    R -.-> B[(Persistent reservation ledger)]
    V -.-> H[(Local graph checkpoints)]
    X -.-> H
    DB --> D[Hash-bound document workbench]
    D --> O
```

LangGraph owns graph-level state and branching. Native LLM tool selection occurs only inside BoundedOrchestrator; the deterministic branches can run in parallel, but paid research is deliberately not parallelized. The independent verifier checks provenance and never permits model promotion to Active. A completed matching thread can be read from its checkpoint; unfinished threads are blocked until reviewed. No payment occurs unless explicitly authorized. A failed or unknown provider outcome does not refund a reservation. The local service binds to loopback only. Original file hashes, extracted text and translated views are separate. A planned project is never an open tender.

## Defense checklist

1. Run `bash scripts/local_check.sh` before the defense. Keep the printed path to its isolated evidence directory.
2. Start the checked archive UI in a second terminal with `TENDERSCOUT_DB="<evidence-directory>/registry.sqlite3" .venv/bin/python -m scripts.serve_local`. Open [the local UI](http://127.0.0.1:8000), search for “OPGW 24 Core,” and select the August 2026 source. Show its official PDF link, the evidence and the tender's archive status. Switch the UI between English and Russian.
3. Explain the [current LangGraph trace](../reports/evidence/final_offline_trace.json). Show the plan, three real tool dispatches with model replies supplied by a mock, independent validation and the stop reason. Use the [live OpenAI example](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/47590722336) for evidence of actual model tool selection.
4. Keep `.venv/bin/python -m pytest -v tests/test_week15_guardrails.py tests/test_research_graph.py` ready for the unseen challenge. Explain what blocked the action, where the rejection was logged and which state was preserved.
5. Present the paper using the [5–7 minute outline](PAPER_PRESENTATION_NOTES.md). Distinguish the controlled TenderScout comparisons from the paper's results and from the archived notice check. Disclose AI coding assistance.

An optional real-model run of the current graph uses `.venv/bin/python -m scripts.academic_demo --live --authorize-paid` with the OpenAI key in the local ignored `.env`. The demo uses an archived notice and its persistent reservation limits. Show the result and trace rather than running a fresh market sweep in the timed demonstration.

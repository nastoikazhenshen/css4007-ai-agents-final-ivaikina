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

1. Execute `bash scripts/local_check.sh`; show the isolated reports directory and Git SHA.
2. Explain a three-call offline trace; clearly say the model replies are mocked.
3. Run `.venv/bin/python -m pytest -v tests/test_week15_guardrails.py tests/test_research_graph.py` and explain the four mandatory scenarios.
4. Reproduce `.venv/bin/python -m tests.test_temporal_reliability` and discuss synthetic cases vs real evaluation.
5. Show EN/RU UI switching and source-bound original documents.
6. If separately authorized, run the live demo and inspect measured calls, outcome and remaining reservation budget.
7. Present the research paper using the linked outline. State the remaining limitations and AI assistance.

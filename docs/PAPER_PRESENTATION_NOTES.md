# Research paper presentation preparation (5–7 minutes)

**Paper:** Musa Shams, *LayerRAG-Bench: A Cross-Layer Reliability Benchmark for Agentic Retrieval-Augmented Generation*, arXiv v1, 29 July 2026. [Original preprint](https://arxiv.org/html/2607.27353v1). Preprint; do not describe as peer-reviewed.

Use the following seven-slide speaking outline. The project runs a smaller, domain-specific experiment on procurement documents.

| Slide | Approx. time | Speaking focus |
| --- | ---: | --- |
| 1. Research problem | 45 s | A cited answer can still use obsolete or wrong-session evidence. In procurement, quoting an expired original notice does not establish a current bid deadline. |
| 2. Prior work | 40 s | Retrieval and groundedness evaluation, tool-use and structured-output benchmarks. Explain why accurate retrieval alone does not solve operational failure. |
| 3. Contribution | 45 s | Controlled, layer-specific fault testing and matched strict-versus-repair modes. Show the distinction between schema faults and missing or invalid evidence. |
| 4. Method | 70 s | The corpus has 80 policy units, 160 documents and 240 correlated task variants. The live matrix crosses 9 models, 9 scenarios, 2 contract modes and 240 tasks: 38,880 records. |
| 5. Metric and experiment | 70 s | Explain Section 2.3: strict success combines answer exactness, retrieval of all required evidence, grounded citations and valid tool contracts. Redraw a small subset of Table 4, with axes and source. |
| 6. Results and limits | 65 s | Schema drift: 0.000 strict versus 0.913 repair. Stale, missing, permission-denied and wrong-session scenarios stay at zero. Synthetic correlated tasks and historical answer-bearing metadata limit generalization. |
| 7. Relevance to my agent | 55 s | The tender card adds field-specific SQLite full-text retrieval to the existing selection. In a paired synthetic comparison, the old selector located 5 of 15 labelled excerpts and the augmented selector located 15 of 15. A separate test accepts known field-name drift after repair and rejects wrong-tender evidence, fabricated quotes and invented numbers. |

## Questions to rehearse

- Why can a grounded answer be wrong? A quote from an old or unrelated tender may be genuine but not valid evidence for the current decision.
- Why not repair every failure? A contract repair cannot create a missing document or authorize prohibited access.
- What is the distinction between strict success and safe resolution? An explicit non-answer may be desirable under unsafe evidence but is not a correct-answer success.
- What is our own demonstrated result? Run `python -m scripts.evaluate_document_rag` from the project directory. Explain the baseline versus augmented retrieval results on the same three fixtures. The measurement counts original passages recovered at the expected page. Real document accuracy and live model performance require further evaluation.
- Why is LangGraph not itself the scientific contribution? A framework is an execution abstraction. The research question is whether controlled evidence and adaptive research measurably improve the outcome.

Source: original paper, Sections 1–4 and 7, Tables 1, 4, 5 and 7. No published paper result is presented as our own.

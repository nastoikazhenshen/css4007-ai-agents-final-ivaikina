# Research Paper Selection — Semester Week 14 (A level)

## Title

LayerRAG-Bench: A Cross-Layer Reliability Benchmark for Agentic Retrieval-Augmented Generation

## Authors

Musa Shams

## Original Public Release Date

29 July 2026 (arXiv v1). This falls within the required 22 June–22 December 2026 window.

## Paper Link

- https://arxiv.org/abs/2607.27353
- Full text: https://arxiv.org/html/2607.27353v1
- Benchmark code: https://github.com/MusaShams/layerrag-bench

## Relevance and Technical Contribution

The preprint studies operational faults in agentic RAG across retrieval, evidence freshness, tool contracts, availability, permissions, completeness, metadata, and session context. Its controlled benchmark includes 240 tasks, nine fault scenarios and two contract modes; the live experiment evaluates nine models. The authors report that schema normalization improves schema-drift success from 0 to 0.913, but does not repair stale, missing, unauthorized or wrong-session evidence.

This is relevant to my tender research agent: an exact citation can come from an obsolete procurement notice. I will adapt the paper's layer-specific evaluation principle and safe-resolution approach to a deterministic deadline verification guard. The existing seven read-only tools and bounded agent remain unchanged. The guard distinguishes known-format normalization from evidence freshness, identity, amendments and unavailable-source failures. It cannot infer missing facts or grant Active status.

This is an adaptation of the paper's methodology, not an implementation of its full benchmark or a claim that my application has a vector retrieval index.

## Figure, Algorithm, or Experiment to Explain

I will explain Section 2, Table 1 (fault scenarios and targeted layers), the strict success criterion in Section 2.3, and the strict-versus-repair comparison. I will contrast exact source grounding with current validity, then demonstrate a small procurement-domain before/after experiment: clean evidence, superseded deadlines, conflicting amendments, schema drift, unavailable evidence and wrong-tender documents. The evaluator will distinguish answerable cases from cases where abstention is the safe outcome. Controlled fault fixtures and genuine source observations will be reported separately.

The paper's limitations include correlated question variants, controlled operational rather than adversarial failures, and a focused integration study with one model. It is a preprint, not claimed to be peer-reviewed. The project's own evaluation will not extrapolate from a small selected sample to national tender coverage.

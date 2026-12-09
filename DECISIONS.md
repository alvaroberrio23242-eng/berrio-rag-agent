# Design decisions

Short notes on why the project looks the way it does.

## Retrieval: BM25 in pure Python
No embeddings and no vector database. The corpus is a small portfolio of project descriptions, so keyword retrieval is enough, runs for free and is easy to test. The CI evaluation measures it (see the run summary and the `eval-report` artifact).

## The agent only reads
It lists projects, checks a public demo and searches the index. It never writes, so a bad model answer cannot change anything.

## Abstention is lexical
`docs_rag.buscar` returns nothing when half or more of the distinct query words appear nowhere in the index (`UMBRAL_AUSENTES = 0.5`). A score threshold did not separate answerable from unanswerable questions: BM25 scored a real question and an unanswerable one about the same project identically. Limit: the threshold was chosen on the same 20 questions as the eval, so it is a heuristic, not a benchmark.

## Evaluation: small and honest
20 fixed questions with P@1, Recall@3 and MRR. It is a sanity check, not a benchmark, and the README says so. One known miss is kept as is, not relabelled to inflate the metric.

## Left out on purpose
Embeddings, a vector store, write actions and an LLM-based judge. Each can be added when a measured problem justifies it.
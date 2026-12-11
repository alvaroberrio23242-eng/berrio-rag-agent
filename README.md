# berrio-rag-agent

[![CI](https://github.com/alvaroberrio23242-eng/berrio-rag-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/alvaroberrio23242-eng/berrio-rag-agent/actions/workflows/ci.yml)

Read-only AI agent that answers questions about a portfolio of software projects.
Flask API + keyword retrieval (**BM25, pure Python, no embeddings, no vector database**) + Google Gemini through its REST API with function calling.

Code comments are in Spanish.

## How it works

```mermaid
flowchart LR
    U[Client] -->|POST /api/agent| A[Flask app]
    A --> G[Gemini API]
    G -->|function calls| T[Agent tools]
    T --> R[BM25 retriever]
    T --> C[Project catalog]
    R --> I[(docs_index.json)]
    C --> J[(applications.json)]
    T --> G
    G --> A
    A -->|answer| U
```

The agent only reads: it lists projects, checks a public demo and searches the indexed public documentation. The model never chooses a URL.

## Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/agent` | Ask a question: `{"pregunta": "..."}`. Disabled unless `AGENT_ENABLED` is set |
| POST | `/api/agent/stream` | Same, as Server-Sent Events |
| GET | `/api/projects` | Public project catalog |
| GET | `/api/projects/<slug>` | One catalog entry |
| GET | `/health` | Health check (agent flag and key presence, never the key) |

## Retrieval evaluation

`scripts/eval_rag.py` runs 20 fixed questions against the retriever only (no Gemini call). Result of the last run:

| Group | Questions | P@1 | Recall@3 | MRR |
|-------|-----------|-----|----------|-----|
| nombre | 5 | 5/5 | 5/5 | 1.000 |
| ajuste | 6 | 5/6 | 6/6 | 0.917 |
| held | 6 | 6/6 | 6/6 | 1.000 |

Small sample: this is a sanity check, not a benchmark.

Each CI run publishes this report in the run summary and as the `eval-report` artifact.

**Abstention:** `docs_rag.buscar` returns nothing when half or more of the distinct query words appear nowhere in the index (`UMBRAL_AUSENTES = 0.5`). On the 3 no-evidence questions of the eval it now abstains 3/3, and the 17 answerable questions keep their results. The threshold was chosen on these same 20 questions, so treat it as a heuristic: a short query with a synonym missing from the index may abstain when it should not. The check is lexical (unseen words), not semantic.

## Run locally (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
copy .env.example .env     # set GOOGLE_API_KEY and AGENT_ENABLED=true
python -m pytest -q
python scripts/eval_rag.py
python -m flask --app web.app run
```

## Configuration

| Variable | Purpose |
|----------|---------|
| `GOOGLE_API_KEY` | Google AI Studio key, needed only with the agent enabled |
| `AGENT_ENABLED` | `1`, `true` or `yes` enables the agent endpoints (off by default) |
| `GEMINI_MODEL` | Optional model name; empty uses the default in `web/agent.py` |
| `RAG_PROJECTS_ROOT` | Only for regenerating the index: folder that contains the project folders |

## Regenerating the index

`scripts/build_docs_index.py` reads the READMEs of sibling project folders (listed in `FUENTES`) and rewrites `web/data/docs_index.json`, skipping text that looks like paths or secrets. It needs local copies of those projects, so it is a maintainer step and is not run in CI.

## CI

GitHub Actions: lint (serious errors only), app import, pytest (fails if no test is collected) and the retrieval evaluation.

## Security

- The agent is read-only and disabled by default (`AGENT_ENABLED`).
- The model never chooses a URL: demo checks use URLs from the catalog, and they do not follow redirects.
- The API key is sent in the `x-goog-api-key` header; `tests/test_stream_seguridad.py` covers the streaming endpoint.
- Questions are validated: non-empty string, 300 characters max.

More details in [SECURITY.md](SECURITY.md) and [DECISIONS.md](DECISIONS.md).
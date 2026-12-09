# Security policy

## Reporting a vulnerability

Please do not publish exploit details in a public issue. Report privately by email to berriobenjamin16@gmail.com, or open an issue that only says you have a security report and I will reply with a private channel.

## What the code does (as implemented in this repository)

- The agent is read-only and stays disabled unless `AGENT_ENABLED` is `1`, `true` or `yes`.
- The Gemini API key is read from the `GOOGLE_API_KEY` environment variable. No key is stored in the repository, and `.env` is git-ignored.
- The model never chooses a URL: outbound requests go through a fixed catalog and an SSRF guard in `web/agent.py`.
- Input limits: questions are capped at 300 characters and the tool loop at 3 steps (`MAX_PREGUNTA`, `MAX_PASOS`).
- The retrieval index only contains public project documentation. `scripts/build_docs_index.py` filters out text that looks like local paths or secrets before writing it.

## Known limits

- No similarity threshold yet: out-of-scope questions can still return weak matches from the retriever (see the README).
- This is a personal portfolio project, not a hardened production service.
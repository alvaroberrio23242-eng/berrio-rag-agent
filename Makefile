.PHONY: test eval lint run

test:
	python -m pytest -q

eval:
	python scripts/eval_rag.py

lint:
	ruff check . --select E9,F63,F7,F82

run:
	python -m flask --app web.app run

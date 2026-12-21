.PHONY: install demo dashboard test lint report

install:
	pip install -r requirements-dev.txt && pip install -e . --no-deps

demo:            ## build the demo warehouse (Jun-Dec 2026) and write the latest report to data/outbox
	bizpulse backfill && bizpulse daily --dry-run

dashboard:
	streamlit run app/streamlit_app.py

test:
	pytest -q

lint:
	ruff check .

report:
	bizpulse report --no-llm

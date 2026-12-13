PYTHON ?= python

.PHONY: install test run dashboard lint

install:
	$(PYTHON) -m pip install -e ".[dev]"

test:
	$(PYTHON) -m pytest --cov=briefcheck --cov-report=term-missing

run:
	$(PYTHON) -m briefcheck run --briefs data/briefs --posts data/posts/posts.json --out out/

dashboard: run
	@echo "Dashboard generated at out/dashboard.html"

lint:
	ruff check src tests


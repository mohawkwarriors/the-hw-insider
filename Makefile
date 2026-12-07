.PHONY: help lint build build-force drafts new serve clean

TITLE ?= Untitled Issue
SLUG ?=
TAGS ?= Mechanical Design, Tolerances
PORT ?= 8000

help:
	@echo "Blueprint Kit v4 — Weekly Publication Targets"
	@echo "  make lint          Run static + rendered v4 figure lint across all diagram sets"
	@echo "  make build         Build deployable multi-article site/ (hash-cached PNGs + OG cards)"
	@echo "  make build-force   Rebuild site/ and re-export all 2x PNGs & OG cards"
	@echo "  make drafts        Build site/ including status: draft issues"
	@echo "  make new TITLE=\"...\" [SLUG=...] [TAGS=\"...\"]  Scaffold next numbered draft issue"
	@echo "  make serve         Serve site/ locally on http://localhost:$(PORT)"
	@echo "  make clean         Remove generated site/ and figure hash cache"

lint:
	python3 scripts/test_guardrails.py
	@for dir in diagrams/*/; do \
		if [ -f "$${dir}generate_figures.py" ]; then \
			echo "Checking $$dir..."; \
			python3 scripts/figure_lint.py "$$dir" || exit 1; \
		fi; \
	done
	@for page in site/issues/*/index.html; do \
		if [ -f "$$page" ]; then \
			echo "Checking $$page..."; \
			python3 scripts/figure_lint.py "$$page" || exit 1; \
		fi; \
	done

build:
	python3 scripts/build_site.py

build-force:
	python3 scripts/build_site.py --force-figures

drafts:
	python3 scripts/build_site.py --include-drafts

new:
	@if [ -n "$(SLUG)" ]; then \
		python3 scripts/new_issue.py "$(TITLE)" --slug "$(SLUG)" --tags "$(TAGS)"; \
	else \
		python3 scripts/new_issue.py "$(TITLE)" --tags "$(TAGS)"; \
	fi

serve: build
	python3 -m http.server $(PORT) --directory site

clean:
	rm -rf site .cache

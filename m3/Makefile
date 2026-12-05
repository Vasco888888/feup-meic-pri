# Solr index for the exoplanets collection
#
# Run it from the repository root with
#   make -C m3 <target>
# or from inside m3/ with `make <target>`. It needs Docker and the collection built by `make -C m1`.
#
# Usage:
#   make        start Solr, create the schema and index the collection
#   make up     start Solr and wait until the exoplanets core answers
#   make schema create the fields and analyzers
#   make index  load data/processed/collection.jsonl
#   make queries run the information needs and save the top 30 papers to evaluation/baseline/results.csv (needs the index)
#   make evaluate compute the precision metrics, AP, MAP and the precision-recall curves from evaluation/baseline/results_labeled.csv
#   make ablation run setup B without one component at a time, top 30 in evaluation/ablation_b/results.csv
#   make down   stop Solr (the index is kept in a Docker volume)
#
# Override the interpreter with e.g. `make PY=python`.

ROOT := ..
VENV ?= $(ROOT)/.venv
ifeq ($(OS),Windows_NT)
PY   ?= $(VENV)/Scripts/python
else
PY   ?= $(VENV)/bin/python
endif
CORE := http://localhost:8983/solr/exoplanets

.DEFAULT_GOAL := index
.PHONY: index schema up queries evaluate ablation down help

help:
	@echo "make         start Solr, create the schema and index the collection"
	@echo "make up      start Solr and wait until the core answers"
	@echo "make schema  create the fields and analyzers"
	@echo "make index   load the collection"
	@echo "make queries run the information needs and save the top 30 to evaluation/baseline/results.csv"
	@echo "make evaluate compute the precision metrics, AP, MAP and the precision-recall curves"
	@echo "make ablation run the ablation of setup B, top 30 in evaluation/ablation_b/results.csv"
	@echo "make down    stop Solr"

up:
	docker compose up -d
	@until curl -sf $(CORE)/admin/ping > /dev/null; do sleep 2; done

schema: up
	$(PY) 01_create_schema.py

index: schema
	$(PY) 02_index_collection.py

queries: up
	$(PY) 03_run_queries.py

evaluate:
	$(PY) 04_evaluate_results.py

ablation: up
	$(PY) 05_run_ablation.py

down:
	docker compose down

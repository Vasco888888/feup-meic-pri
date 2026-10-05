# Exoplanet abstracts collection pipeline
#
# Layout assumed (the scripts resolve data/ as ../data relative to themselves):
#   Makefile
#   .env                 <- contains ADS_API_TOKEN=...
#   requirements.txt
#   scripts/01_download_ps.py ... 06_characterize_collection.py
#   data/raw, data/processed   <- created by the scripts
#
# Usage:
#   make install       create .venv and install dependencies
#   make               run the whole pipeline (steps 01-05)
#   make characterize  build the collection if needed, then run step 06
#   make clean         delete processed data (keeps downloads)
#   make distclean     delete all data and the virtualenv
#
# Override the interpreter with e.g. `make PY=python`.

VENV    ?= .venv
PY      ?= $(VENV)/bin/python
SCRIPTS ?= ./
RAW     := data/raw
PROC    := data/processed
CHAR    := $(PROC)/characterization

.DEFAULT_GOAL := collection
.PHONY: all install collection characterize clean distclean check-env help

help:
	@echo "make install       create $(VENV) and install dependencies"
	@echo "make collection    run steps 01-05 (download, filter, abstracts, clean, build)"
	@echo "make characterize  run step 06 (report, terms.csv, overview.png)"
	@echo "make all           collection + characterize"
	@echo "make clean         remove processed data"
	@echo "make distclean     remove all data and $(VENV)"

all: collection characterize

install: $(VENV)/.installed

$(VENV)/.installed: requirements.txt
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install --upgrade pip
	$(VENV)/bin/pip install -r requirements.txt
	touch $@

# 01: full Planetary Systems table from the NASA Exoplanet Archive
$(RAW)/ps.csv: $(SCRIPTS)/01_download_ps.py
	$(PY) $<

# 02: keep rows whose reference is an ADS paper
$(PROC)/ps_ads.csv: $(SCRIPTS)/02_filter_ads.py $(RAW)/ps.csv
	$(PY) $<

# 03: download titles/abstracts from ADS (needs ADS_API_TOKEN in .env)
$(RAW)/ads.json: $(SCRIPTS)/03_download_abstracts.py $(PROC)/ps_ads.csv | check-env
	$(PY) $<

# 04: strip HTML/XML markup from abstracts and titles
$(PROC)/ads_clean.json: $(SCRIPTS)/04_clean_abstracts.py $(RAW)/ads.json
	$(PY) $<

# 05: merge archive rows with abstracts into one document per row
$(PROC)/collection.jsonl: $(SCRIPTS)/05_build_collection.py $(PROC)/ps_ads.csv $(PROC)/ads_clean.json
	$(PY) $<

collection: $(PROC)/collection.jsonl

# 06: dataset characterization
$(CHAR)/report.txt: $(SCRIPTS)/06_characterize_collection.py $(PROC)/collection.jsonl
	$(PY) $<

characterize: $(CHAR)/report.txt

check-env:
	@test -f .env && grep -q '^ADS_API_TOKEN=.' .env || \
		{ echo "Error: .env with ADS_API_TOKEN=<your token> is required for step 03"; exit 1; }

clean:
	rm -rf $(PROC)

distclean:
	rm -rf data $(VENV)

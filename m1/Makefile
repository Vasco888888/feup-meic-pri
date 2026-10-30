# Exoplanet abstracts collection pipeline
#
# Paths are relative to m1/, so run it from the repository root with
#   make -C m1 <target>
# or from inside m1/ with `make <target>`. Relative paths keep it working when the
# repository path contains spaces.
#
# Layout:
#   .env                 <- contains ADS_API_TOKEN=...
#   m1/Makefile, m1/requirements.txt, m1/01_download_ps.py ... 06_characterize_collection.py
#   data/raw, data/processed   <- created by the scripts
#
# Usage:
#   make install       create .venv in the repository root and install dependencies
#   make               run steps 01-05 (builds the collection)
#   make characterize  build the collection if needed, then run step 06
#   make all           collection + characterize
#   make clean         delete processed data (keeps downloads)
#   make distclean     delete all data and the virtualenv
#
# Override the interpreter with e.g. `make PY=python`.

ROOT    := ..
VENV    ?= $(ROOT)/.venv
ifeq ($(OS),Windows_NT)
BASEPY  ?= python
PY      ?= $(VENV)/Scripts/python
else
BASEPY  ?= python3
PY      ?= $(VENV)/bin/python
endif
SCRIPTS := .
RAW     := $(ROOT)/data/raw
PROC    := $(ROOT)/data/processed
CHAR    := $(PROC)/characterization

.DEFAULT_GOAL := collection
.PHONY: all install collection characterize clean distclean check-env help

help:
	@echo "make install       create $(VENV) and install dependencies"
	@echo "make collection    run steps 01-05 (download, filter, abstracts, clean, build)"
	@echo "make characterize  run step 06 (report, terms.csv, figure in report/m1/)"
	@echo "make all           collection + characterize"
	@echo "make clean         remove processed data"
	@echo "make distclean     remove all data and $(VENV)"

all: collection characterize

install: $(VENV)/.installed

$(VENV)/.installed: $(SCRIPTS)/requirements.txt
	$(BASEPY) -m venv $(VENV)
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -r $(SCRIPTS)/requirements.txt
	touch $@

# 01: full Planetary Systems table from the NASA Exoplanet Archive
$(RAW)/ps.csv: $(SCRIPTS)/01_download_ps.py
	$(PY) $<

# 02: keep rows whose reference is an ADS paper
$(PROC)/ps_ads.csv: $(SCRIPTS)/02_filter_ads.py $(RAW)/ps.csv
	$(PY) $<

# 03: download titles/abstracts from ADS (needs ADS_API_TOKEN in .env)
$(RAW)/ads.json: $(SCRIPTS)/03_download_abstracts.py $(PROC)/ps_ads.csv
	@$(MAKE) --no-print-directory check-env
	$(PY) $<

# 04: remove HTML/XML markup from abstracts and titles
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
	@test -f $(ROOT)/.env && grep -q '^ADS_API_TOKEN=.' $(ROOT)/.env || \
		{ echo "Error: .env with ADS_API_TOKEN=<your token> is required for step 03"; exit 1; }

clean:
	rm -rf $(PROC)

distclean:
	rm -rf $(ROOT)/data $(VENV)

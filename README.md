# Exoplanet Literature Search

Search system that links NASA Exoplanet Archive parameters to the abstracts of the papers they come from (via ADS).

Developed by Group 64 for the Processamento e Recuperação de Informação (PRI) course at FEUP (2026/2027).

## Team members

| Name | Student number |
|------|----------------|
| Adilson Silva | up202212352 |
| Rui Félix | up202603371 |
| Tiago Silva | up202603365 |
| Vasco Sá | up202306731 |

## Setup

```
python -m venv .venv
.venv\Scripts\activate       # Windows
source .venv/bin/activate    # Linux/macOS
pip install -r m1/requirements.txt
cp .env.example .env         # Windows cmd: copy .env.example .env
```

Set `ADS_API_TOKEN` in `.env` with a token from your [ADS account settings](https://ui.adsabs.harvard.edu/user/settings/token).

## Running the pipeline

### M1: collection

The M1 pipeline is in `m1/`. Run the scripts in order from the repository root:

```
python m1/01_download_ps.py             # Planetary Systems table -> data/raw/ps.csv
python m1/02_filter_ads.py              # keep ADS-linked rows -> data/processed/ps_ads.csv
python m1/03_download_abstracts.py      # abstracts, titles, citations -> data/raw/ads.json
python m1/04_clean_abstracts.py         # remove markup -> data/processed/ads_clean.json
python m1/05_build_collection.py        # -> data/processed/collection.jsonl
python m1/06_characterize_collection.py # statistics and figure -> report/
```

With `make` installed, `make -C m1 install` creates the virtual environment, `make -C m1` builds the collection (steps 01-05) and `make -C m1 all` also runs step 06. Run `make -C m1 help` for the other targets.

### M2: Solr index

The M2 files are in `m2/`. They need [Docker](https://www.docker.com/) and the collection built in M1. Solr runs at http://localhost:8983/solr:

```
docker compose -f m2/docker-compose.yml up -d   # Solr 10 with the exoplanets core
python m2/01_create_schema.py                   # fields and analyzers
python m2/02_index_collection.py                # collection.jsonl -> Solr, one document per row
python m2/03_run_queries.py                     # run queries and save results to m2/evaluation/
python m2/04_evaluate_results.py                # metrics and curves from the labeled results -> m2/evaluation/
```

Use `docker compose -f m2/docker-compose.yml down` to stop Solr; the index is kept in a Docker volume.

With `make` installed, `make -C m2` runs the three steps (starts Solr, creates the schema and indexes the collection) and `make -C m2 down` stops Solr. Run `make -C m2 help` for the other targets.

### M3: search system

The M3 files are in `m3/`. They start from the M2 scripts and use the same Solr core, `exoplanets`, so stop the M2 container before starting this one. The queries return the top 30 papers per information need and setup. The semantic retrieval is in `m3/semantic/` and the other explorations in `m3/explorations/`. Results, labels and metrics are in `m3/evaluation/baseline/` (setups A and B), `m3/evaluation/ablation_b/`, `m3/evaluation/semantic/`, `m3/evaluation/metadata_filtering/`, `m3/evaluation/reranking/`, `m3/evaluation/query_expansion/` and `m3/evaluation/combined/`.

```
python m3/01_create_schema.py                   # fields and analyzers
python m3/02_index_collection.py                # collection.jsonl -> Solr, one document per row
python m3/03_run_queries.py                     # run queries and save the top 30 results to m3/evaluation/baseline/
python m3/04_evaluate_results.py                # metrics and curves from the labeled results -> m3/evaluation/baseline/
python m3/05_run_ablation.py                    # setup B without one component at a time -> m3/evaluation/ablation_b/
```

The same `make -C m3` targets exist as in M2, plus `make -C m3 ablation`. To evaluate other results, pass the labeled file: `python m3/04_evaluate_results.py m3/evaluation/ablation_b/results_labeled.csv`.

The semantic retrieval needs `pip install sentence-transformers` and a second core, `exoplanets_semantic`, that holds one document per chunk of an abstract with its embedding (bge-small). `docker compose -f m3/docker-compose.yml up -d` creates both cores:

```
python m3/semantic/01_create_schema.py          # vector field of the exoplanets_semantic core
python m3/semantic/02_index_chunks.py 3 1 0     # chunks of 3, 1 and 0 (whole abstract) sentences
python m3/semantic/03_run_queries.py            # semantic and hybrid retrieval -> m3/evaluation/semantic/
```

The individual explorations are in `m3/explorations/`. Each script writes results that can then be evaluated with `m3/04_evaluate_results.py`.

**Cross-encoder reranking** (`m3/explorations/reranking.py`): two setups — `B-rerank` reranks the top-100 BM25 candidates with `cross-encoder/ms-marco-MiniLM-L-12-v2`; `BS-rerank` merges BM25 and semantic (bge-small) candidates before reranking, widening the recall pool. Results in `m3/evaluation/reranking/`; `plot_reranking.py` draws the figure of the report (`report/pr-curve-reranking.pdf`).

```
python m3/explorations/reranking.py
python m3/04_evaluate_results.py m3/evaluation/reranking/results_labeled.csv
python m3/explorations/plot_reranking.py
```

**Metadata filtering** (`m3/explorations/metadata_filtering.py`): the needs that state physical conditions (IN2: `st_teff` < 4000 K and `pl_rade` < 2; IN3: `pl_rade` >= 8 and `pl_orbper` < 10 d) restrict Setup B with a filter query on the planet parameters. `B-filter` drops the rows with a missing value, `B-filter-missing` keeps them, and `B-boost` multiplies the score of the rows that meet the conditions by 1.2 instead of filtering. The other needs are run as Setup B. Results in `m3/evaluation/metadata_filtering/`; `plot_metadata_filtering.py` draws the figure of the report (`report/pr-curve-metadata.pdf`).

```
python m3/explorations/metadata_filtering.py
python m3/04_evaluate_results.py m3/evaluation/metadata_filtering/results_labeled.csv
python m3/explorations/plot_metadata_filtering.py
```

**Query expansion with pseudo-relevance feedback** (`m3/explorations/query_expansion.py`): the top 10 papers of a first ranking are assumed relevant, the 10 terms that best characterize them (stemmed tf-idf centroid, query terms removed) are added to the query of Setup B as a boost query with weight 0.5, and the query is run again. `B-PRF` takes the feedback papers from Setup B, `BS-PRF` from semantic retrieval (S3), so both the `exoplanets` and `exoplanets_semantic` cores must be up. `--sweep` adds variants with k = 5 feedback papers, n = 20 terms and weight 0.3. Needs `pip install sentence-transformers nltk`. Results and the expansion terms of each run are in `m3/evaluation/query_expansion/`; labels already given in the other evaluations are copied to `results_labeled.csv`, and `--propagate` copies each new hand label to the other rows of the same paper. `plot_query_expansion.py` draws the figure of the report (`report/pr-curve-query-expansion.pdf`).

```
python m3/explorations/query_expansion.py --sweep
# label the empty rows of m3/evaluation/query_expansion/results_labeled.csv, then
python m3/explorations/query_expansion.py --propagate
python m3/04_evaluate_results.py m3/evaluation/query_expansion/results_labeled.csv
python m3/explorations/plot_query_expansion.py
```

**Combined retrieval** (`m3/explorations/combined.py`): the components that helped in the other explorations in one ranking, with the parameters each had in its own exploration. `H3` is the reciprocal rank fusion of the semantic ranking S3 and Setup B, `B-PRF-n20` is Setup B expanded with the terms of its best papers, `B-boost` is the metadata boost of IN2 and IN3, `C-PRF` fuses S3 with the expanded Setup B, `C-PRF-boost` adds the metadata boost and `C-all` also uses Setup B without the title weight (`B-title`, from the ablation). Both cores must be up, and it needs `pip install sentence-transformers nltk`. Results in `m3/evaluation/combined/`.

```
python m3/explorations/combined.py
python m3/04_evaluate_results.py m3/evaluation/combined/results_labeled.csv
```

### Search interface

`m3/interface/` is a web interface over the `exoplanets` core, built with Flask (`pip install flask`). It needs the Solr container running with the collection indexed. Results are grouped by paper and show the planets each paper reports, with the query terms highlighted and a link to the paper on ADS. The page offers Setup A, Setup B or Setup B with reranking as ranking (the last reorders the top 100 papers of Setup B with the cross-encoder of the reranking exploration, needs `sentence-transformers` and loads the model at the first reranked query), sorting by relevance, citations or date, filters on the planet and star parameters (as in the metadata filtering exploration, with an option to drop rows with missing values), facets on the discovery method, facility and year counted in papers, and presets for the conditions of IN2 and IN3.

```
python m3/interface/app.py                      # then open http://localhost:5000
```

## Report

The report is in `report/`. `report/report-64.pdf` is the compiled version of `report/report-64.tex`, which is built with `pdflatex` and `bibtex`. The delivered versions are tagged `m1`, `m2` and `m3`.
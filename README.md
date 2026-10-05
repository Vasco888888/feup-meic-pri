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

The M1 pipeline is in `m1/`. Run the scripts in order from the repository root:

```
python m1/01_download_ps.py             # Planetary Systems table -> data/raw/ps.csv
python m1/02_filter_ads.py              # keep ADS-linked rows -> data/processed/ps_ads.csv
python m1/03_download_abstracts.py      # abstracts, titles, citations -> data/raw/ads.json
python m1/04_clean_abstracts.py         # remove markup -> data/processed/ads_clean.json
python m1/05_build_collection.py        # -> data/processed/collection.jsonl
python m1/06_characterize_collection.py # statistics and figure -> report/
```

With `make` installed, `make -C m1 install` creates the virtual environment, `make -C m1` builds the collection (steps 01-05) and `make -C m1 all` also runs step 06. Run `make -C m1 help` for the other targets. `make` does not handle spaces in the repository path.

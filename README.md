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
.venv\Scripts\activate
pip install -r m1/requirements.txt
cp .env.example .env
```

Set `ADS_API_TOKEN` in `.env` with a token from your [ADS account settings](https://ui.adsabs.harvard.edu/user/settings/token).

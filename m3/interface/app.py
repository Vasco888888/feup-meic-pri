"""Search interface for the exoplanet literature collection.

A Flask app over the Solr core `exoplanets` (one document per archive row). Results are grouped by
paper (bibcode), and each paper shows the planets whose parameters it reports. The page offers:

  * a free-text query, run with Setup A or Setup B (the same parameters as m3/03_run_queries.py), or
    with Setup B followed by the cross-encoder of the reranking exploration (B-rerank in
    m3/explorations/reranking.py): the top 100 papers of Setup B, after the filters, are reordered
    by the cross-encoder, so that ranking only lists those 100 papers
  * filters on the planet and star parameters, as in the metadata filtering exploration
    (m3/explorations/metadata_filtering.py): a row must meet every condition, and rows with a
    missing value pass unless the strict option is on
  * facets on the discovery method, facility and year, counted in papers
  * highlighting of the query terms, sorting and pagination

Usage: python m3/interface/app.py   (then open http://localhost:5000)
Needs the Solr container of m3/docker-compose.yml with the collection indexed. The reranking needs
sentence-transformers; the model is loaded at the first reranked query.
"""
import json
import math
import re
from collections import OrderedDict
from threading import Lock

import requests
from flask import Flask, render_template, request, url_for
from markupsafe import Markup, escape

SELECT = "http://localhost:8983/solr/exoplanets/select"
PER_PAGE = 10
PLANETS_PER_PAPER = 300  # rows fetched per paper to list its planets (the largest paper has about 140)

B_PARAMS = {
    "qf": "title_en^2 abstract_en",
    "bf": "log(sum(citation_count,1))",
    "pf": "title_en^2 abstract_en", "ps": 8,
    "pf2": "title_en^2 abstract_en", "ps2": 3,
    "pf3": "title_en^2 abstract_en", "ps3": 4,
}
SETUPS = {
    "B": {"label": "Setup B (stemming, title weight, phrases, citations)", "params": B_PARAMS},
    "A": {"label": "Setup A (baseline, plain text)", "params": {"qf": "title abstract"}},
    "B-rerank": {"label": "Setup B + reranking (cross-encoder over the top 100 papers of Setup B)",
                 "params": B_PARAMS, "rerank": True},
}

# Reranking, as B-rerank in m3/explorations/reranking.py
CE_MODEL = "cross-encoder/ms-marco-MiniLM-L-12-v2"
RERANK_DEPTH = 100
RERANK_CACHE_SIZE = 64  # reranked orders kept, so that paging does not run the model again

SORTS = {
    "relevance": ("Relevance", "score desc"),
    "citations": ("Most cited", "citation_count desc, score desc"),
    "newest": ("Newest", "pl_pubdate desc, score desc"),
}

# Numeric fields that can be filtered: (field, label, unit)
RANGES = [
    ("pl_rade", "Planet radius", "R⊕"),
    ("pl_bmasse", "Planet mass", "M⊕"),
    ("pl_orbper", "Orbital period", "days"),
    ("pl_eqt", "Equilibrium temperature", "K"),
    ("st_teff", "Star temperature", "K"),
    ("sy_dist", "Distance", "pc"),
]

FACETS = [
    ("discoverymethod", "Discovery method"),
    ("disc_facility", "Discovery facility"),
    ("disc_year", "Discovery year"),
]

# The information needs of the evaluation: code, short name and query
EXAMPLES = [
    ("IN1", "Molecular detections", "exoplanet atmosphere detection water vapor"),
    ("IN2", "M dwarf habitability", "habitable zone rocky planet M dwarf"),
    ("IN3", "Inflated hot Jupiters", "inflated hot Jupiter radius heating mechanism"),
    ("IN4", "Divergent estimates", "revised mass radius estimate discrepancy exoplanet"),
    ("IN5", "Atmospheric escape", "exoplanet atmospheric escape mass loss"),
]

# Filter presets taken from the conditions of IN2 and IN3 in the metadata filtering exploration
PRESETS = [
    ("Rocky planets around M dwarfs", {"pl_rade_max": "2", "st_teff_max": "4000"}),
    ("Hot Jupiters", {"pl_rade_min": "8", "pl_orbper_max": "10"}),
]

PRE, POST = "\x02", "\x03"  # highlight markers, replaced after escaping the text

app = Flask(__name__)


def number(value):
    try:
        return float(value) if value not in (None, "") else None
    except ValueError:
        return None


def solr_term(value):
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def range_filter(args):
    """One row-level filter with every parameter condition, so that all hold on the same row."""
    strict = args.get("strict") == "1"
    clauses = []
    for field, _, _ in RANGES:
        low, high = number(args.get(f"{field}_min")), number(args.get(f"{field}_max"))
        if low is None and high is None:
            continue
        condition = f"{field}:[{'*' if low is None else low} TO {'*' if high is None else high}]"
        clauses.append(condition if strict else f"({condition} OR (*:* -{field}:[* TO *]))")
    return " AND ".join(clauses)


def highlight_query(query):
    """Plain OR query on the stored fields, for highlighting only (one-letter terms are skipped)."""
    terms = [re.sub(r'([+\-&|!(){}\[\]^"~*?:\\/])', r"\\\1", t) for t in query.split() if len(t) > 1]
    if not terms:
        return None
    joined = " ".join(terms)
    return f"title:({joined}) OR abstract:({joined})"


# LaTeX in the abstracts (348 of the 2,665 papers have $...$ math): symbols, then wrappers to drop
SYMBOLS = {
    "oplus": "⊕", "odot": "☉", "sun": "☉", "star": "⋆", "ast": "*", "pm": "±", "mp": "∓", "sim": "∼",
    "simeq": "≃", "approx": "≈", "lt": "&lt;", "gt": "&gt;", "le": "≤", "leq": "≤", "leqslant": "≤",
    "ge": "≥", "geq": "≥", "geqslant": "≥", "lesssim": "≲", "gtrsim": "≳", "ll": "≪", "gg": "≫",
    "times": "×", "cdot": "·", "circ": "°", "prime": "′", "perp": "⊥", "equiv": "≡", "propto": "∝",
    "langle": "⟨", "rangle": "⟩", "infty": "∞", "%": "%",
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "eta": "η", "theta": "θ",
    "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν", "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ",
    "upsilon": "υ", "phi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω", "Gamma": "Γ", "Delta": "Δ",
    "Omega": "Ω", "Sigma": "Σ",
    "sin": "sin", "cos": "cos", "log": "log", "ln": "ln", "exp": "exp", "deg": "deg", "min": "min",
}
SPACES = {",": "\u2009", ";": " ", ":": " ", " ": " ", "quad": " ", "qquad": " "}


def readable(html):
    """Turn the LaTeX of an (already escaped) abstract into plain text with sub- and superscripts."""
    s = html.replace("\\mbox{--}", "–").replace("--", "–")
    s = re.sub(r"\\kern\s*-?[\d.]+\w*", "", s)
    s = re.sub(r"\\([,;: ])", lambda m: SPACES[m.group(1)], s)
    s = re.sub(r"\\(q?quad)\b", " ", s)
    s = re.sub(r"\\%", "%", s)
    s = re.sub(r"\\[!>]|\\(?=\d)", "", s)  # negative and medium spaces, stray backslashes
    s = re.sub(r"\\([A-Za-z]+)", lambda m: SYMBOLS.get(m.group(1), "" if len(m.group(1)) > 1 else m.group(1)), s)
    s = s.replace("~", "\u00a0")
    for _ in range(6):  # innermost groups first
        s = re.sub(r"\^\{([^{}]*)\}", r"<sup>\1</sup>", s)
        s = re.sub(r"_\{([^{}]*)\}", r"<sub>\1</sub>", s)
        s = re.sub(r"\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\^([+\-]?[\w.]+|⋆|⊕|☉)", r"<sup>\1</sup>", s)
    s = re.sub(r"(?<=[A-Za-z\d)>])_([\w.]+|⋆|⊕|☉)", r"<sub>\1</sub>", s)
    s = re.sub(r"<(su[bp])>\s+", r"<\1>", s)
    s = re.sub(r"\s+</(su[bp])>", r"</\1>", s)
    s = re.sub(r"<(su[bp])>-", r"<\1>−", s)
    s = re.sub(r"\s*±\s*", " ± ", s)
    s = re.sub(r"[   ]{2,}", " ", s)
    # a value with an upper and a lower uncertainty: stack them
    s = re.sub(r"<sup>([^<]*)</sup><sub>([^<]*)</sub>|<sub>([^<]*)</sub><sup>([^<]*)</sup>",
               lambda m: f'<span class="unc"><sup>{m.group(1) or m.group(4)}</sup>'
                         f'<sub>{m.group(2) or m.group(3)}</sub></span>', s)
    return s.replace("$", "")


def marked(text):
    """Escape the text, make its LaTeX readable and turn the highlight markers into <mark> tags."""
    return Markup(readable(str(escape(text))).replace(PRE, "<mark>").replace(POST, "</mark>"))


PLANET_FIELDS = ["pl_name", "hostname", "pl_rade", "pl_bmasse", "pl_orbper", "pl_eqt", "st_teff",
                 "st_spectype", "sy_dist", "discoverymethod", "disc_year"]


def planets_of(docs):
    """One entry per planet, from the first row that reports it; missing values are None."""
    seen, planets = set(), []
    for doc in docs:
        name = doc.get("pl_name")
        if name and name not in seen:
            seen.add(name)
            planets.append({field: doc.get(field) for field in PLANET_FIELDS})
    # natural order, so that Kepler-9 b comes before Kepler-11 b
    return sorted(planets, key=lambda p: [int(t) if t.isdigit() else t.lower()
                                          for t in re.split(r"(\d+)", p["pl_name"])])


def fetch_planets(bibcodes, fq):
    """Planets of the papers on the page, from the rows that pass the same filters as the search.

    A second request, so that the search itself fetches one row per paper: a few catalogue papers
    have more than 2,000 rows. Returns the planets per paper (up to PLANETS_PER_PAPER rows read)
    and the number of distinct planets per paper.
    """
    if not bibcodes:
        return {}, {}
    response = requests.get(SELECT, params={
        "q": "*:*", "fq": fq + ["bibcode:(" + " OR ".join(solr_term(b) for b in bibcodes) + ")"],
        "rows": len(bibcodes), "group": "true", "group.field": "bibcode", "group.limit": PLANETS_PER_PAPER,
        "fl": ",".join(PLANET_FIELDS),
        "json.facet": json.dumps({"papers": {"type": "terms", "field": "bibcode", "limit": -1,
                                             "facet": {"planets": "unique(pl_name)"}}}),
    }, timeout=15)
    response.raise_for_status()
    data = response.json()
    planets = {g["groupValue"]: planets_of(g["doclist"]["docs"]) for g in data["grouped"]["bibcode"]["groups"]}
    counts = {b["val"]: b["planets"] for b in data["facets"].get("papers", {}).get("buckets", [])}
    return planets, counts


_cross_encoder = None
_model_lock = Lock()
_rerank_cache = OrderedDict()


def cross_encoder():
    """The cross-encoder, loaded at the first reranked query (it takes a few seconds)."""
    global _cross_encoder
    with _model_lock:
        if _cross_encoder is None:
            from sentence_transformers import CrossEncoder
            _cross_encoder = CrossEncoder(CE_MODEL)
    return _cross_encoder


def reranked_order(query, fq, params):
    """Bibcodes of the top RERANK_DEPTH papers of Setup B under the filters, in the order of the cross-encoder.

    The text given to the model is the same as in the exploration: "Title: ...\nAbstract: ...".
    """
    key = (query, tuple(fq))
    if key in _rerank_cache:
        _rerank_cache.move_to_end(key)
        return _rerank_cache[key]
    response = requests.get(SELECT, params={
        **{k: v for k, v in params.items() if k != "json.facet"}, "q": query, "fq": fq, "hl": "false",
        "rows": RERANK_DEPTH, "start": 0, "sort": "score desc", "fl": "bibcode,title,abstract",
        "group.ngroups": "false"}, timeout=15)
    response.raise_for_status()
    docs = [g["doclist"]["docs"][0] for g in response.json()["grouped"]["bibcode"]["groups"]]
    order = []
    if docs:
        pairs = [(query, f"Title: {d.get('title', '')}\nAbstract: {d.get('abstract', '')}") for d in docs]
        scores = cross_encoder().predict(pairs)
        order = [d["bibcode"] for _, d in sorted(zip(scores, docs), key=lambda x: -x[0])]
    _rerank_cache[key] = order
    if len(_rerank_cache) > RERANK_CACHE_SIZE:
        _rerank_cache.popitem(last=False)
    return order


def search(args):
    query = args.get("q", "").strip()
    setup = args.get("setup") if args.get("setup") in SETUPS else "B"
    sort = args.get("sort") if args.get("sort") in SORTS else "relevance"
    page = max(1, int(args.get("page", 1)) if str(args.get("page", 1)).isdigit() else 1)
    # the cross-encoder needs a query and only orders by relevance; otherwise Setup B is used
    rerank = SETUPS[setup].get("rerank", False) and bool(query) and sort == "relevance"

    params = {
        "defType": "edismax", "q.alt": "*:*",
        "rows": PER_PAGE, "start": (page - 1) * PER_PAGE,
        "sort": SORTS[sort][1],
        "group": "true", "group.field": "bibcode", "group.limit": 1, "group.ngroups": "true",
        "fl": "id,bibcode,title,abstract,citation_count,pl_pubdate,score",
        **SETUPS[setup]["params"],
    }
    if query:
        params["q"] = query
    fq = []
    parameters = range_filter(args)
    if parameters:
        fq.append(parameters)
    selected = {}
    for field, _ in FACETS:
        values = [v for v in args.getlist(field) if v]
        selected[field] = values
        if values:
            fq.append(f"{{!tag={field}}}{field}:(" + " OR ".join(solr_term(v) for v in values) + ")")
    params["fq"] = fq

    facets = {field: {"type": "terms", "field": field, "limit": 8, "sort": "papers desc",
                      "facet": {"papers": "unique(bibcode)"}, "domain": {"excludeTags": field}}
              for field, _ in FACETS}
    params["json.facet"] = json.dumps(facets)

    hl = highlight_query(query) if query else None
    if hl:
        # hl.q only drives the highlighting; the lucene parser joins the terms with OR by default
        params.update({"hl": "true", "hl.fl": "title,abstract", "hl.q": hl, "hl.qparser": "lucene",
                       # fragments of about three lines, cut at words so that they start near the terms
                       "hl.method": "unified", "hl.fragsize": 220, "hl.bs.type": "WORD",
                       "f.title.hl.fragsize": 0, "hl.tag.pre": PRE, "hl.tag.post": POST})

    order, facet_data, unavailable = None, None, False
    if rerank:
        try:
            order = reranked_order(query, fq, params)
        except ImportError:  # sentence-transformers is not installed: Setup B alone
            rerank, unavailable = False, True
    if rerank:
        # the facets count every paper that matches, as in the other setups
        response = requests.get(SELECT, params={**params, "rows": 0, "start": 0, "hl": "false"}, timeout=15)
        response.raise_for_status()
        facet_data = response.json().get("facets", {})
        # then the papers of the page, with their highlights
        page_bibcodes = order[(page - 1) * PER_PAGE: page * PER_PAGE]
        params.pop("json.facet")
        params.update({"start": 0, "rows": max(1, len(page_bibcodes)), "fq": fq + [
            "bibcode:(" + " OR ".join(solr_term(b) for b in page_bibcodes) + ")" if page_bibcodes else "-*:*"]})

    response = requests.get(SELECT, params=params, timeout=15)
    response.raise_for_status()
    data = response.json()

    grouped = data["grouped"]["bibcode"]
    if order is not None:
        position = {b: i for i, b in enumerate(order)}
        grouped["groups"].sort(key=lambda g: position.get(g["groupValue"], len(order)))
        grouped["ngroups"] = len(order)
    highlights = data.get("highlighting", {})
    planets, planet_counts = fetch_planets([g["groupValue"] for g in grouped["groups"]], fq)
    papers = []
    for group in grouped["groups"]:
        top = group["doclist"]["docs"][0]
        hl_doc = highlights.get(top["id"], {})
        abstract = top.get("abstract", "")
        snippet = hl_doc.get("abstract", [None])[0]
        plain = snippet.replace(PRE, "").replace(POST, "") if snippet else None
        if not snippet:  # no highlight: the start of the abstract, cut at a word
            snippet = abstract if len(abstract) <= 240 else abstract[:240].rsplit(" ", 1)[0] + " …"
        papers.append({
            "bibcode": group["groupValue"],
            "title": marked(hl_doc["title"][0] if hl_doc.get("title") else top.get("title", "")),
            "snippet": marked(snippet),
            "snippet_cut": plain is not None and not abstract.startswith(plain),
            "abstract": marked(abstract),
            # "see more" when the abstract is longer than the snippet
            "long": len(abstract) > len(plain or snippet) + 20,
            "citations": top.get("citation_count"),
            "date": top.get("pl_pubdate"),
            "planets": planets.get(group["groupValue"], []),
            "planet_count": planet_counts.get(group["groupValue"], 0),
        })

    if facet_data is None:
        facet_data = data.get("facets", {})
    facet_lists = []
    for field, label in FACETS:
        buckets = [{"value": str(b["val"]), "papers": b.get("papers", 0)}
                   for b in facet_data.get(field, {}).get("buckets", [])]
        shown = {b["value"] for b in buckets}
        buckets += [{"value": v, "papers": 0} for v in selected[field] if v not in shown]
        for b in buckets:
            b["selected"] = b["value"] in selected[field]
        facet_lists.append({"field": field, "label": label, "buckets": buckets})

    total = grouped.get("ngroups", 0)
    return {
        "query": query, "setup": setup, "sort": sort, "page": page, "reranked": rerank,
        "rerank_ignored": SETUPS[setup].get("rerank", False) and not rerank, "rerank_unavailable": unavailable,
        "total": total, "pages": max(1, math.ceil(total / PER_PAGE)),
        "papers": papers, "facets": facet_lists,
        "active_filters": bool(parameters) or any(selected.values()),
    }


def url_with(**changes):
    """Current URL with some parameters replaced (None removes them); the page goes back to 1."""
    args = request.args.copy()
    args.pop("page", None)
    for key, value in changes.items():
        args.pop(key, None)
        if value is not None:
            args[key] = value
    return url_for("index", **args.to_dict(flat=False))


def toggle_facet(field, value):
    args = request.args.copy()
    args.pop("page", None)
    values = args.getlist(field)
    args.setlist(field, [v for v in values if v != value] if value in values else values + [value])
    return url_for("index", **args.to_dict(flat=False))


def page_url(page):
    args = request.args.copy()
    args["page"] = str(page)
    return url_for("index", **args.to_dict(flat=False))


def preset_url(values):
    args = {"q": request.args.get("q", ""), "setup": request.args.get("setup", "B"),
            "sort": request.args.get("sort", "relevance"), **values}
    return url_for("index", **args)


def active_filters():
    """The filters in use, as (label, URL without that filter), for the chips above the results."""
    args = request.args
    chips = []
    for field, label, unit in RANGES:
        low, high = number(args.get(f"{field}_min")), number(args.get(f"{field}_max"))
        if low is None and high is None:
            continue
        if low is not None and high is not None:
            condition = f"{low:g}–{high:g}"
        else:
            condition = f"≥ {low:g}" if high is None else f"≤ {high:g}"
        chips.append((f"{label} {condition} {unit}", url_with(**{f"{field}_min": None, f"{field}_max": None})))
    if args.get("strict") == "1" and chips:
        chips.append(("Only known values", url_with(strict=None)))
    for field, label in FACETS:
        for value in args.getlist(field):
            if value:
                chips.append((f"{label}: {value}", toggle_facet(field, value)))
    return chips


# Journals of the corpus, from the five letters after the year in the bibcode: (short name, full name)
JOURNALS = {
    "A&A": ("A&A", "Astronomy & Astrophysics"),
    "AJ": ("AJ", "The Astronomical Journal"),
    "ApJ": ("ApJ", "The Astrophysical Journal"),
    "MNRAS": ("MNRAS", "Monthly Notices of the Royal Astronomical Society"),
    "Natur": ("Nature", "Nature"),
    "ApJS": ("ApJS", "The Astrophysical Journal Supplement Series"),
    "PASP": ("PASP", "Publications of the Astronomical Society of the Pacific"),
    "NatAs": ("Nat. Astron.", "Nature Astronomy"),
    "PASJ": ("PASJ", "Publications of the Astronomical Society of Japan"),
    "Sci": ("Science", "Science"),
    "arXiv": ("arXiv", "arXiv preprint"),
    "AcA": ("AcA", "Acta Astronomica"),
    "JKAS": ("JKAS", "Journal of the Korean Astronomical Society"),
    "RNAAS": ("RNAAS", "Research Notes of the AAS"),
    "RAA": ("RAA", "Research in Astronomy and Astrophysics"),
    "AN": ("AN", "Astronomische Nachrichten"),
    "PASA": ("PASA", "Publications of the Astronomical Society of Australia"),
    "PSJ": ("PSJ", "The Planetary Science Journal"),
    "JAVSO": ("JAVSO", "Journal of the American Association of Variable Star Observers"),
    "PNAS": ("PNAS", "Proceedings of the National Academy of Sciences"),
    "SciA": ("Sci. Adv.", "Science Advances"),
    "Ap&SS": ("Ap&SS", "Astrophysics and Space Science"),
    "NewAR": ("New Astron. Rev.", "New Astronomy Reviews"),
}


def journal(bibcode):
    """Short and full name of the journal of a paper, read from its bibcode (e.g. 2016PASP..128b4401S)."""
    code = bibcode[4:9].rstrip(".")
    if code == "ApJ" and bibcode[13:14] == "L":
        return "ApJL", "The Astrophysical Journal Letters"
    return JOURNALS.get(code, (code, code))


def fmt(value, digits=2):
    if value is None:
        return None
    return f"{value:.{digits}f}".rstrip("0").rstrip(".") if digits else f"{value:.0f}"


def star_color(teff):
    """Approximate color of the host star from its effective temperature."""
    if teff is None:
        return "#8a8fa8"
    for limit, color in [(3700, "#ff7b54"), (5200, "#ffb26b"), (6000, "#ffe58f"), (7500, "#fff4dc")]:
        if teff < limit:
            return color
    return "#a9c8ff"


app.jinja_env.globals.update(url_with=url_with, toggle_facet=toggle_facet, page_url=page_url,
                             preset_url=preset_url, star_color=star_color, fmt=fmt,
                             active_filters=active_filters, journal=journal)


@app.route("/")
def index():
    context = {"setups": SETUPS, "sorts": SORTS, "ranges": RANGES, "examples": EXAMPLES,
               "presets": PRESETS, "args": request.args, "error": None, "result": None}
    try:
        context["result"] = search(request.args)
    except requests.RequestException as exc:
        context["error"] = f"Could not reach Solr at {SELECT} ({exc.__class__.__name__}). Is the container running?"
    return render_template("index.html", **context)


if __name__ == "__main__":
    app.run(port=5000, debug=False)

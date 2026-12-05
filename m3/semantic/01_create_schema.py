"""Define the fields of the exoplanets_semantic core: one Solr document per chunk of a paper.

`size` is the number of sentences of the chunk (0 = the whole abstract), so that several chunk sizes
can share the same core and be selected with a filter query.
"""
import requests

CORE = "http://localhost:8983/solr/exoplanets_semantic"
DIMENSIONS = 384  # bge-small-en-v1.5

response = requests.post(f"{CORE}/schema", json={
    "add-field-type": {"name": "vector", "class": "solr.DenseVectorField",
                       "vectorDimension": DIMENSIONS, "similarityFunction": "cosine"},
    "add-field": [
        {"name": "bibcode", "type": "string", "indexed": True, "stored": True},
        {"name": "size", "type": "pint", "indexed": True, "stored": True},
        {"name": "chunk", "type": "text_general", "indexed": False, "stored": True},
        {"name": "vector", "type": "vector", "indexed": True, "stored": True},
    ],
})
response.raise_for_status()
print("Schema created")

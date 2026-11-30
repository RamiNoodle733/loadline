"""National Weather Service forecast discussions: what the forecasters themselves expect.

Several times a day each NWS office publishes an Area Forecast Discussion: the reasoning behind its
forecast, fronts and their timing, heat or freeze concerns, and how confident it is. The agent
searches the latest discussion from the three offices covering Dallas, Houston, San Antonio and
Austin, issued before the forecast's deadline. Texts come from the Iowa Environmental Mesonet's
archive of NWS products, which lets past days be replayed with only what existed at the time.

Each discussion is split into passages by section (aviation, marine and fire-weather sections are
dropped) and searched with a small local embedding model, falling back to keyword search.
"""
import re

import numpy as np
import pandas as pd
import requests

from ..config import MODEL_CACHE, NWS_OFFICES, RAW_NWS

ARCHIVE = "https://mesonet.agron.iastate.edu/cgi-bin/afos/retrieve.py"
HEADERS = {"User-Agent": "energy-forecast-research/0.1"}
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
SKIP_SECTIONS = ("AVIATION", "MARINE", "FIRE WEATHER")
HEADER = re.compile(r"^\.([A-Z][A-Z0-9 /&'()-]*?)\.\.\.(.*)$")
ISSUED = re.compile(r"^\d{3,4} (AM|PM) [A-Z]{3,4} \w{3} \w{3} \d{1,2} \d{4}$")
PASSAGE_CHARS = 900


def fetch(office, before_utc):
    """Text of the latest discussion from `office` issued before `before_utc` (cached on disk)."""
    before = pd.Timestamp(before_utc).tz_convert("UTC")
    path = RAW_NWS / f"AFD{office}_before_{before:%Y%m%dT%H%MZ}.txt"
    if path.exists():
        return path.read_text(encoding="utf-8")
    params = {"pil": f"AFD{office}", "fmt": "text", "limit": 1, "edate": f"{before:%Y-%m-%dT%H:%MZ}"}
    response = requests.get(ARCHIVE, params=params, headers=HEADERS, timeout=30)
    response.raise_for_status()
    text = response.text.replace("\r", "")
    if "Area Forecast Discussion" not in text:
        raise ValueError(f"no forecast discussion from {office} before {before}")
    RAW_NWS.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return text


def passages(text, office):
    """Split one discussion into searchable passages, each tagged with office, issue time and section."""
    lines = [line.rstrip() for line in text.splitlines()]
    issued = next((line.strip() for line in lines if ISSUED.match(line.strip())), "unknown time")
    sections, title, body = [], None, []

    def flush():
        if title and not any(skip in title for skip in SKIP_SECTIONS):
            sections.append((title, body[:]))

    for line in lines:
        match = HEADER.match(line.strip())
        if match:
            flush()
            title, body = match.group(1).strip(" /"), ([match.group(2).strip()] if match.group(2).strip() else [])
        elif line.strip() in ("&&", "$$"):
            flush()
            title, body = None, []
        elif title:
            body.append(line)
    flush()

    return [{"office": office, "office_name": NWS_OFFICES.get(office, office), "issued": issued,
             "section": title, "text": chunk}
            for title, body in sections for chunk in _chunks(body)]


def _chunks(body):
    """Join wrapped lines into paragraphs, then paragraphs into passages of about PASSAGE_CHARS."""
    paragraphs = [" ".join(p.split()) for p in "\n".join(body).split("\n\n")]
    chunk = ""
    for paragraph in filter(None, paragraphs):
        if chunk and len(chunk) + len(paragraph) > PASSAGE_CHARS:
            yield chunk
            chunk = ""
        chunk = f"{chunk} {paragraph}".strip()
    if chunk:
        yield chunk


class Library:
    """Passages from the latest discussions, searchable by meaning (or keywords as a fallback)."""

    def __init__(self, items, use_embeddings=True):
        self.items = items
        self.method = "keyword overlap"
        self.vectors = None
        if use_embeddings and items:
            try:
                from fastembed import TextEmbedding
                MODEL_CACHE.mkdir(parents=True, exist_ok=True)
                self.model = TextEmbedding(EMBEDDING_MODEL, cache_dir=str(MODEL_CACHE))
                vectors = np.array(list(self.model.passage_embed([i["text"] for i in items])))
                self.vectors = vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
                self.method = f"embedding similarity ({EMBEDDING_MODEL})"
            except Exception as error:  # no network for the model download, etc.
                print(f"Embedding search unavailable ({error}); using keyword search.")

    @classmethod
    def load(cls, before_utc, offices=NWS_OFFICES, use_embeddings=True):
        items, problems = [], []
        for office in offices:
            try:
                items += passages(fetch(office, before_utc), office)
            except Exception as error:
                problems.append(f"{office}: {error}")
        library = cls(items, use_embeddings=use_embeddings)
        library.problems = problems
        return library

    def sources(self):
        seen = {}
        for item in self.items:
            seen.setdefault(item["office"], (item["office_name"], item["issued"]))
        return [{"office": o, "office_name": n, "issued": t} for o, (n, t) in seen.items()]

    def search(self, query, office="any", count=4):
        pool = [k for k, item in enumerate(self.items) if office in ("any", item["office"])]
        if not pool:
            return []
        if self.vectors is not None:
            query_vector = np.array(list(self.model.query_embed([query])))[0]
            scores = self.vectors[pool] @ (query_vector / np.linalg.norm(query_vector))
        else:
            words = set(re.findall(r"[a-z]{3,}", query.lower()))
            scores = np.array([len(words & set(re.findall(r"[a-z]{3,}", self.items[k]["text"].lower())))
                               / np.sqrt(1 + len(self.items[k]["text"]) / 200) for k in pool])
        order = np.argsort(-scores)[:count]
        return [{**{key: self.items[pool[k]][key] for key in ("office_name", "issued", "section", "text")},
                 "match": round(float(scores[k]), 3)} for k in order]

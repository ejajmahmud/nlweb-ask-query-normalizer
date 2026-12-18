# NLWeb Ask Query Normalizer ⚡

<p align="center">
  <img src="assets/architecture.svg" alt="NLWeb Ask Query Normalizer Architecture" width="100%">
</p>

<p align="center">
  <a href="https://github.com/ejajmahmud/nlweb-ask-query-normalizer/releases"><img src="https://img.shields.io/github/v/release/ejajmahmud/nlweb-ask-query-normalizer?color=blue&label=version" alt="GitHub release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.9+-3776AB.svg?style=flat&logo=python&logoColor=white" alt="Python 3.9+"></a>
  <a href="https://github.com/ejajmahmud/nlweb-ask-query-normalizer/actions"><img src="https://img.shields.io/badge/tests-passing-brightgreen.svg" alt="Tests"></a>
</p>

**NLWeb Ask Query Normalizer** is a production-ready developer tool and connector: Normalizes NLWeb /ask natural-language queries with Schema.org item-type constraints, decontextualized history rewrites, streaming flags, and injection stripping.

---

## 🚀 Problem Statement

NLWeb /ask endpoints turn open-ended natural-language queries and multi-turn prev histories into structured Schema.org retrieval calls; raw conversational inputs often suffer from anaphoric ambiguity, inconsistent item_type casing, malformed streaming flags, or embedded prompt-injection markers.

---

## ⚡ Architecture Flow

```mermaid
flowchart LR
    Ask["NLWeb /ask Request"] --> Guard["Prompt Injection & Tag Stripper"]
    Guard --> Hist["Conversation Prev Decontextualizer"]
    Ask --> Type["Schema.org item_type Normalizer"]
    Ask --> Mode["Streaming & Site Flag Gate"]
    Hist --> Out["NormalizedAskQuery"]
    Type --> Out
    Mode --> Out
```

---

## 📊 Performance Benchmarks

| Metric | Raw Query Forward | Basic Lowercase Trim | NLWeb Ask Query Normalizer | Improvement |
|---|---|---|---|---|
| Follow-up Context Loss | Drops prior topic | Drops prior topic | Decontextualizes `prev` turns | **Accurate multi-turn recall** |
| Prompt Injection Risk | Passed verbatim | Passed verbatim | Strips control tags & overrides | **Clean retrieval queries** |
| Schema.org Type Drift | Free-form strings | Exact match only | Canonicalizes Recipe/Product/etc | **Zero type mismatch** |

---

## 🛠️ Installation & Quickstart

```bash
pip install nlweb_ask_query_normalizer
```

### Python API

```python
from nlweb_ask_query_normalizer import normalize_ask_query

req = {
    "query": "make it vegan under $30",
    "prev": ["quick pasta recipes for dinner"],
    "item_type": "recipes",
    "site": "recipes.example.com",
    "streaming": "true",
    "mode": "summarize",
}
norm = normalize_ask_query(req)
print(norm.safe, norm.item_type, norm.streaming, norm.normalized_query)
```

### CLI Usage

```bash
nlweb-ask-query-normalizer --help
```

---

## 📄 License

MIT License © 2026 Ejaj Mahmud

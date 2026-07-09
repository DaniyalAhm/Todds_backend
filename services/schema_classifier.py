import json
import os
from functools import lru_cache
from typing import Dict, Iterable, Optional


ZERO_SHOT_ENABLED = os.getenv("HF_ZERO_SHOT_ENABLED", "1").lower() in {"1", "true", "yes", "on"}
ZERO_SHOT_MODEL = os.getenv("HF_ZERO_SHOT_MODEL", "facebook/bart-large-mnli")


def _node_text(node: Dict) -> str:
    parts = []
    for key in ("@type", "headline", "name", "title", "description", "articleSection", "author", "publisher"):
        value = node.get(key)
        if value:
            parts.append(f"{key}: {json.dumps(value, ensure_ascii=True)}")
    if not parts:
        parts.append(json.dumps(node, ensure_ascii=True)[:1500])
    return "\n".join(parts)[:3000]


@lru_cache(maxsize=1)
def _classifier():
    if not ZERO_SHOT_ENABLED:
        return None
    try:
        from transformers import pipeline
    except Exception:
        return None
    try:
        return pipeline("zero-shot-classification", model=ZERO_SHOT_MODEL)
    except Exception:
        return None


def classify_node(node: Dict, candidate_labels: Iterable[str]) -> Optional[Dict]:
    classifier = _classifier()
    if classifier is None:
        return None
    labels = list(candidate_labels)
    if not labels:
        return None
    try:
        result = classifier(_node_text(node), labels, multi_label=True)
    except Exception:
        return None
    return {
        "labels": result.get("labels", []),
        "scores": result.get("scores", []),
    }


def top_label_score(node: Dict, candidate_labels: Iterable[str], label: str) -> float:
    result = classify_node(node, candidate_labels)
    if not result:
        return 0.0
    for candidate, score in zip(result["labels"], result["scores"]):
        if candidate == label:
            return float(score)
    return 0.0

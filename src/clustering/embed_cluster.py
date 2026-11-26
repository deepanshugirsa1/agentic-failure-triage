"""Embeddings-based clustering + dedupe (offline TF-IDF stand-in)."""

from __future__ import annotations

import numpy as np
from sklearn.cluster import MiniBatchKMeans
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def cluster_issues(
    texts: list[str], n_clusters: int = 12, seed: int = 0
) -> tuple[np.ndarray, object]:
    vectorizer = TfidfVectorizer(max_features=2000, ngram_range=(1, 2))
    X = vectorizer.fit_transform(texts)
    k = min(n_clusters, max(1, len(texts) // 5))
    model = MiniBatchKMeans(n_clusters=k, random_state=seed, n_init=3, batch_size=256)
    labels = model.fit_predict(X)
    return labels, (vectorizer, X, model)


def cluster_representatives(X, labels: np.ndarray, model) -> dict[int, int]:
    """Index of the row closest to each centroid.

    Closeness is cosine similarity in the same TF-IDF space as the clusterer.
    The chosen row is a representative example, not a diagnosed root cause.
    """
    reps: dict[int, int] = {}
    centers = model.cluster_centers_
    for cluster in np.unique(labels):
        idx = np.where(labels == cluster)[0]
        sims = cosine_similarity(X[idx], centers[int(cluster)].reshape(1, -1)).ravel()
        reps[int(cluster)] = int(idx[int(np.argmax(sims))])
    return reps


def top_terms_for_cluster(vectorizer, X, labels: np.ndarray, cluster: int, k: int = 6) -> list[str]:
    """Highest-weighted terms in a cluster centroid. This describes similar text."""
    idx = np.where(labels == cluster)[0]
    if len(idx) == 0:
        return []
    centroid = np.asarray(X[idx].mean(axis=0)).ravel()
    names = np.asarray(vectorizer.get_feature_names_out())
    order = centroid.argsort()[::-1]
    terms = []
    for position in order:
        if centroid[position] <= 0 or len(terms) >= k:
            break
        terms.append(str(names[position]))
    return terms


def dedupe_within_clusters(
    texts: list[str], labels: np.ndarray, X, threshold: float = 0.92
) -> list[bool]:
    """Return keep-mask: True = canonical issue, False = near-duplicate."""
    keep = [True] * len(texts)
    for c in np.unique(labels):
        idx = np.where(labels == c)[0]
        for i, a in enumerate(idx):
            if not keep[a]:
                continue
            for b in idx[i + 1 :]:
                if not keep[b]:
                    continue
                sim = cosine_similarity(X[a], X[b])[0, 0]
                if sim >= threshold:
                    keep[b] = False
    return keep

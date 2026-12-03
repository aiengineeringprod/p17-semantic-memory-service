"""Memory map projection: deterministic PCA to two dimensions, computed per request.

Power iteration with deflation on the centred data matrix. Pure Python, no numpy, so
the result is reproducible and the image stays small. The projection is for display
only; distances on the map are not similarity scores.
"""

import math

METHOD = "pca-2d-power-iteration"


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def _normalise(v: list[float]) -> list[float]:
    norm = math.sqrt(_dot(v, v))
    return [0.0] * len(v) if norm == 0 else [x / norm for x in v]


def fit_pca_2d(vectors: list[list[float]], iterations: int = 80) -> tuple[list[float], list[list[float]], list[float]]:
    """Return (mean, [component1, component2], explained variance ratios)."""
    n = len(vectors)
    if n == 0:
        return [], [], []
    dim = len(vectors[0])
    mean = [sum(v[i] for v in vectors) / n for i in range(dim)]
    data = [[x - m for x, m in zip(v, mean, strict=True)] for v in vectors]
    total = sum(_dot(row, row) for row in data) or 1.0
    components: list[list[float]] = []
    ratios: list[float] = []
    for component in range(2):
        seed = [((i * 7919 + component * 104729) % 101) / 101.0 - 0.5 for i in range(dim)]
        v = _normalise(seed)
        for _ in range(iterations):
            scores = [_dot(row, v) for row in data]  # X v
            w = [sum(scores[r] * data[r][i] for r in range(n)) for i in range(dim)]  # X^T X v
            v = _normalise(w)
        scores = [_dot(row, v) for row in data]
        ratios.append(sum(s * s for s in scores) / total)
        components.append(v)
        data = [[x - s * c for x, c in zip(row, v, strict=True)] for row, s in zip(data, scores, strict=True)]
    return mean, components, ratios


def project(vector: list[float], mean: list[float], components: list[list[float]]) -> tuple[float, float]:
    centred = [x - m for x, m in zip(vector, mean, strict=True)]
    return _dot(centred, components[0]), _dot(centred, components[1])


def project_all(
    vectors: list[list[float]], query: list[float] | None = None
) -> tuple[list[tuple[float, float]], tuple[float, float] | None, list[float]]:
    """Project every vector (and an optional query) and scale the result into [-1, 1]."""
    mean, components, ratios = fit_pca_2d(vectors)
    if len(components) < 2:
        points = [(0.0, 0.0) for _ in vectors]
        return points, None, ratios
    coords = [project(v, mean, components) for v in vectors]
    query_coords = project(query, mean, components) if query is not None else None
    everything = coords + ([query_coords] if query_coords else [])
    scale = max((max(abs(x), abs(y)) for x, y in everything), default=0.0) or 1.0
    scaled = [(round(x / scale, 4), round(y / scale, 4)) for x, y in coords]
    scaled_query = (
        (round(query_coords[0] / scale, 4), round(query_coords[1] / scale, 4)) if query_coords else None
    )
    return scaled, scaled_query, [round(r, 4) for r in ratios]

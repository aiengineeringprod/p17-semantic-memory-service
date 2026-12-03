import math

from app.embedding import hash_embed
from app.mapping import fit_pca_2d, project_all


def test_empty_and_single_point_maps_are_safe():
    assert project_all([]) == ([], None, [])
    points, query, _ = project_all([[1.0, 0.0, 0.0]])
    assert points == [(0.0, 0.0)] and query is None


def test_first_component_captures_the_dominant_direction():
    vectors = [[t, 0.02 * t, 0.0] for t in range(-5, 6)] + [[0.0, 0.0, 0.0]]
    _, components, ratios = fit_pca_2d(vectors)
    assert abs(abs(components[0][0]) - 1.0) < 1e-3
    assert ratios[0] > 0.99


def test_projection_is_deterministic_and_bounded():
    vectors = [hash_embed(text) for text in ["leave policy", "expense policy", "travel rules", "pizza"]]
    first, _, _ = project_all(vectors)
    second, _, _ = project_all(vectors)
    assert first == second
    assert all(-1.0 <= x <= 1.0 and -1.0 <= y <= 1.0 for x, y in first)


def test_query_point_uses_the_same_basis_and_scale():
    vectors = [hash_embed(text) for text in ["leave policy", "expense policy", "travel rules"]]
    points, query_point, ratios = project_all(vectors, hash_embed("leave policy"))
    assert query_point is not None and len(ratios) == 2
    assert all(math.isfinite(v) for pair in points + [query_point] for v in pair)
    assert max(abs(v) for pair in points + [query_point] for v in pair) <= 1.0 + 1e-9

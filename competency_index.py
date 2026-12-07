"""Scale-anchored competency index, independent of the comparison group.

This is a weighted position within explicitly configured criterion scales, NOT a
validated psychometric measure, a proficiency certification or a TOPSIS score.
All calculations use the same AHP weights as the saved ranking analysis.
"""
from __future__ import annotations

from typing import Sequence

from .decision_methods import DecisionError, _finite, validate_decision_matrix


def competency_indices(matrix: Sequence[Sequence[float]], weights: Sequence[float],
                       directions: Sequence[str], bounds: Sequence[tuple[float, float]]) -> list[float]:
    """Return one score (0–100) per row.

    I_i = 100 * Σ_j w_j * p_ij, with p_ij=(x_ij-min_j)/(max_j-min_j)
    for benefit criteria and p_ij=(max_j-x_ij)/(max_j-min_j) for costs.
    This index depends on configured scales and weights, but NOT on peer scores.
    """
    rows, normalized_weights = validate_decision_matrix(matrix, directions, weights)
    if len(bounds) != len(normalized_weights):
        raise DecisionError("Кількість шкал має відповідати кількості критеріїв.")
    scales = []
    for j, pair in enumerate(bounds):
        try:
            lower, upper = pair
        except (TypeError, ValueError) as exc:
            raise DecisionError(f"Шкала критерію {j + 1} має містити мінімум і максимум.") from exc
        lower = _finite(lower, f"Мінімум критерію {j + 1}")
        upper = _finite(upper, f"Максимум критерію {j + 1}")
        if lower >= upper:
            raise DecisionError(f"Некоректні межі шкали критерію {j + 1}.")
        scales.append((lower, upper))

    results = []
    for i, row in enumerate(rows):
        contribution = 0.0
        for j, value in enumerate(row):
            lower, upper = scales[j]
            if not lower <= value <= upper:
                raise DecisionError(f"Оцінка студента {i + 1} за критерієм {j + 1} виходить за межі шкали.")
            fraction = ((value - lower) / (upper - lower) if directions[j] == "benefit"
                        else (upper - value) / (upper - lower))
            contribution += normalized_weights[j] * fraction
        results.append(max(0.0, min(100.0, contribution * 100)))
    return results

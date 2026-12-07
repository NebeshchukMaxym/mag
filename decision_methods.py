"""Pure-Python, deterministic implementations of the MCDA methods used by the thesis.

AHP: principal-eigenvector priority estimation and Saaty's consistency ratio.
TOPSIS: vector normalization, weighted distances and closeness coefficient.
VIKOR: S, R, Q and acceptable advantage/stability criteria.

Input rows are students, columns are criteria, all in the same order.
No Django imports: these functions can be tested separately from the website.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

RI_TABLE = {1: 0.0, 2: 0.0, 3: 0.58, 4: 0.90, 5: 1.12,
            6: 1.24, 7: 1.32, 8: 1.41, 9: 1.45, 10: 1.49}


class DecisionError(ValueError):
    """Invalid problem specification or numerically unsupported scenario."""


def _finite(number: object, label: str) -> float:
    try:
        result = float(number)
    except (TypeError, ValueError, OverflowError) as exc:
        raise DecisionError(f"{label}: очікується числове значення.") from exc
    if not math.isfinite(result):
        raise DecisionError(f"{label}: значення має бути скінченним.")
    return result


def _weights(raw: Sequence[float], n: int) -> list[float]:
    if len(raw) != n:
        raise DecisionError("Кількість ваг не дорівнює кількості критеріїв.")
    result = [_finite(value, f"Вага {j + 1}") for j, value in enumerate(raw)]
    if any(value < 0 for value in result):
        raise DecisionError("Ваги не можуть бути від’ємними.")
    total = sum(result)
    if total <= 0:
        raise DecisionError("Сума ваг має бути більшою за нуль.")
    return [value / total for value in result]


def validate_decision_matrix(matrix: Sequence[Sequence[float]],
                             directions: Sequence[str], weights: Sequence[float]) -> tuple[list[list[float]], list[float]]:
    if len(matrix) < 2:
        raise DecisionError("Для порівняння потрібно щонайменше два студенти з повними оцінками.")
    n = len(directions)
    if n < 2:
        raise DecisionError("Для порівняння потрібно щонайменше два критерії.")
    if any(direction not in ("benefit", "cost") for direction in directions):
        raise DecisionError("Невідомий напрям критерію: потрібно benefit або cost.")
    result = []
    for i, row in enumerate(matrix):
        if len(row) != n:
            raise DecisionError(f"Студент {i + 1}: неповний набір критеріїв.")
        result.append([_finite(v, f"Оцінка {i + 1}/{j + 1}") for j, v in enumerate(row)])
    return result, _weights(weights, n)


@dataclass(frozen=True)
class AHPResult:
    weights: list[float]
    lambda_max: float
    ci: float
    cr: float
    is_consistent: bool
    matrix: list[list[float]]


def ahp_priority(pairwise: Sequence[Sequence[float]]) -> AHPResult:
    """Pairwise reciprocal matrix; compute principal eigenvector by power iteration."""
    n = len(pairwise)
    if not 2 <= n <= 10:
        raise DecisionError("AHP у цій версії підтримує від 2 до 10 критеріїв.")
    if any(len(row) != n for row in pairwise):
        raise DecisionError("Матриця AHP повинна бути квадратною.")
    a = [[_finite(v, f"AHP {i + 1}/{j + 1}") for j, v in enumerate(row)]
         for i, row in enumerate(pairwise)]
    for i in range(n):
        if abs(a[i][i] - 1.0) > 1e-8:
            raise DecisionError("Діагональні елементи AHP мають дорівнювати 1.")
        for j in range(n):
            if a[i][j] <= 0 or not (1 / 9 - 1e-4 <= a[i][j] <= 9 + 1e-4):
                raise DecisionError("Попарні порівняння мають бути в межах 1/9–9.")
            if not math.isclose(a[i][j] * a[j][i], 1.0, rel_tol=1e-7, abs_tol=1e-7):
                raise DecisionError("Матриця AHP має бути обернено-симетричною.")

    priority = [1.0 / n] * n
    for _ in range(2000):
        multiplied = [sum(a[i][j] * priority[j] for j in range(n)) for i in range(n)]
        total = sum(multiplied)
        if total <= 0 or not math.isfinite(total):
            raise DecisionError("Не вдалося обчислити ваги AHP.")
        updated = [v / total for v in multiplied]
        delta = max(abs(updated[i] - priority[i]) for i in range(n))
        priority = updated
        if delta < 1e-13:
            break
    else:
        raise DecisionError("AHP: ітерації обчислення ваг не збіглися.")

    ratios = [sum(a[i][j] * priority[j] for j in range(n)) / priority[i] for i in range(n)]
    lambda_max = sum(ratios) / n
    ci = max(0.0, (lambda_max - n) / (n - 1))
    cr = (ci / RI_TABLE[n]) if n > 2 else 0.0
    return AHPResult(weights=priority, lambda_max=lambda_max, ci=ci, cr=cr,
                     is_consistent=cr <= 0.1 + 1e-9, matrix=a)


@dataclass(frozen=True)
class TOPSISResult:
    scores: list[float]
    ranks: list[int]
    ideal_best: list[float]
    ideal_worst: list[float]
    distance_best: list[float]
    distance_worst: list[float]
    warnings: list[str]


def _ranks(values: Sequence[float], *, descending: bool) -> list[int]:
    """Competition ranks: ties share rank; following rank skips positions."""
    positions = sorted(range(len(values)), key=lambda i: (-values[i] if descending else values[i], i))
    ranks = [0] * len(values)
    prev_value = None
    current_rank = 0
    for index, row_index in enumerate(positions):
        value = values[row_index]
        if prev_value is None or not math.isclose(value, prev_value, abs_tol=1e-10, rel_tol=1e-10):
            current_rank = index + 1
        ranks[row_index] = current_rank
        prev_value = value
    return ranks


def topsis(matrix: Sequence[Sequence[float]], weights: Sequence[float],
           directions: Sequence[str]) -> TOPSISResult:
    x, w = validate_decision_matrix(matrix, directions, weights)
    m, n = len(x), len(w)
    norms = [math.sqrt(sum(x[i][j] ** 2 for i in range(m))) for j in range(n)]
    zero_cols = [j + 1 for j, norm in enumerate(norms) if norm == 0]
    weighted = [[w[j] * x[i][j] / norms[j] if norms[j] else 0.0 for j in range(n)] for i in range(m)]
    best, worst = [], []
    for j, direction in enumerate(directions):
        column = [weighted[i][j] for i in range(m)]
        best.append(max(column) if direction == "benefit" else min(column))
        worst.append(min(column) if direction == "benefit" else max(column))
    d_best = [math.sqrt(sum((weighted[i][j] - best[j]) ** 2 for j in range(n))) for i in range(m)]
    d_worst = [math.sqrt(sum((weighted[i][j] - worst[j]) ** 2 for j in range(n))) for i in range(m)]
    scores = [d_worst[i] / (d_best[i] + d_worst[i]) if d_best[i] + d_worst[i] > 0 else 0.5
              for i in range(m)]
    warnings = []
    if zero_cols:
        warnings.append("TOPSIS: критерії з нульовою нормою не вплинули на рейтинг: " + ", ".join(map(str, zero_cols)))
    if all(abs(score - 0.5) < 1e-10 for score in scores):
        warnings.append("TOPSIS: однакові оцінки альтернатив не дають однозначного лідера.")
    return TOPSISResult(scores=scores, ranks=_ranks(scores, descending=True),
                        ideal_best=best, ideal_worst=worst, distance_best=d_best,
                        distance_worst=d_worst, warnings=warnings)


@dataclass(frozen=True)
class VIKORResult:
    s: list[float]
    r: list[float]
    q: list[float]
    ranks: list[int]
    acceptable_advantage: bool
    acceptable_stability: bool
    compromise_indices: list[int]
    warnings: list[str]


def vikor(matrix: Sequence[Sequence[float]], weights: Sequence[float],
          directions: Sequence[str], v: float = 0.5) -> VIKORResult:
    x, w = validate_decision_matrix(matrix, directions, weights)
    v = _finite(v, "Коефіцієнт v")
    if not 0 <= v <= 1:
        raise DecisionError("Параметр VIKOR v має бути від 0 до 1.")
    m, n = len(x), len(w)
    distance = [[0.0] * n for _ in range(m)]
    constant_cols = []
    for j, direction in enumerate(directions):
        column = [x[i][j] for i in range(m)]
        high, low = max(column), min(column)
        spread = high - low
        if math.isclose(spread, 0, abs_tol=1e-14):
            constant_cols.append(j + 1)
            continue
        for i in range(m):
            distance[i][j] = w[j] * ((high - x[i][j]) / spread if direction == "benefit"
                                      else (x[i][j] - low) / spread)
    s = [sum(row) for row in distance]
    r = [max(row) for row in distance]
    s_low, s_high, r_low, r_high = min(s), max(s), min(r), max(r)

    def norm(values: Sequence[float], lower: float, upper: float) -> list[float]:
        if math.isclose(lower, upper, abs_tol=1e-14):
            return [0.0] * m
        return [(value - lower) / (upper - lower) for value in values]

    sn, rn = norm(s, s_low, s_high), norm(r, r_low, r_high)
    q = [v * sn[i] + (1 - v) * rn[i] for i in range(m)]
    order = sorted(range(m), key=lambda i: (q[i], i))
    ranks = _ranks(q, descending=False)
    advantage = (q[order[1]] - q[order[0]]) >= (1 / (m - 1)) - 1e-10
    stability = (math.isclose(s[order[0]], s_low, abs_tol=1e-10)
                 or math.isclose(r[order[0]], r_low, abs_tol=1e-10))
    if advantage and stability:
        compromise = [order[0]]
    elif not advantage:
        threshold = q[order[0]] + 1 / (m - 1)
        # In the original VIKOR condition, alternatives must satisfy ΔQ < DQ.
        # The equality case is excluded (and represents acceptable advantage).
        compromise = [i for i in order if q[i] < threshold - 1e-10]
    else:
        compromise = order[:2]
    warnings = []
    if constant_cols:
        warnings.append("VIKOR: однакові значення критеріїв не вплинули на рейтинг: " + ", ".join(map(str, constant_cols)))
    if not advantage or not stability:
        warnings.append("VIKOR: немає підстав оголосити єдине компромісне рішення; показано множину альтернатив.")
    return VIKORResult(s=s, r=r, q=q, ranks=ranks,
                       acceptable_advantage=advantage, acceptable_stability=stability,
                       compromise_indices=compromise, warnings=warnings)

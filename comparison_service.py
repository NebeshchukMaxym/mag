"""Stage 12: reproducible cross-method ranking analysis of stored snapshots.

This report compares rankings, not the native method scores: AHP supplies
weights, TOPSIS maximizes C, VIKOR minimizes Q and the fixed-scale index
maximizes its percentage. Tied observations receive average rank for Spearman.
No probability/significance claim is made for these descriptive metrics.
"""
from __future__ import annotations

import math
from itertools import combinations

METHODS = (
    ("index", "Індекс компетенцій", "competency_score", True, 100.0),
    ("topsis", "TOPSIS", "topsis", True, 1.0),
    ("vikor", "VIKOR", "vikor_q", False, 1.0),
)


def _number(raw, limit):
    """Never coerce missing or malformed historical values into a score."""
    if isinstance(raw, bool):
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(value) or value < -1e-8 or value > limit + 1e-8:
        return None
    return min(limit, max(0.0, value))


def _competition_rank(values, reverse):
    """Rank by score, shared rank on ties, following positions skipped."""
    order = sorted(range(len(values)), key=lambda i: ((-values[i] if reverse else values[i]), i))
    ranks = [None] * len(values)
    last = None
    for place, idx in enumerate(order, 1):
        v = values[idx]
        if last is None or not math.isclose(v, last, abs_tol=1e-8, rel_tol=1e-8):
            shared_place = place
        ranks[idx] = shared_place
        last = v
    return ranks


def _average_ranks(values, reverse):
    order = sorted(range(len(values)), key=lambda i: (-values[i] if reverse else values[i], i))
    result = [0.0] * len(values)
    start = 0
    while start < len(order):
        end = start + 1
        while end < len(order) and math.isclose(values[order[start]], values[order[end]], abs_tol=1e-8, rel_tol=1e-8):
            end += 1
        average = (start + 1 + end) / 2  # 1-based mean of the occupied positions
        for k in range(start, end):
            result[order[k]] = average
        start = end
    return result


def _spearman(a, b):
    if len(a) < 2 or len(b) != len(a):
        return None
    mean_a, mean_b = sum(a) / len(a), sum(b) / len(b)
    x = [v - mean_a for v in a]
    y = [v - mean_b for v in b]
    denom = math.sqrt(sum(v * v for v in x) * sum(v * v for v in y))
    if denom < 1e-12:
        return None
    rho = sum(x[i] * y[i] for i in range(len(x))) / denom
    return round(max(-1.0, min(1.0, rho)), 4)


def _pair_report(rows, first, second):
    left, right = METHODS[first], METHODS[second]
    common = [row for row in rows if row[left[0]] is not None and row[right[0]] is not None]
    n = len(common)
    if n < 2:
        return {"left": left[1], "right": right[1], "n": n, "rho": None,
                "reversals": 0, "ties": 0, "pairs": 0, "equal_ranks": 0,
                "status": "Недостатньо спільних даних"}
    left_vals = [row[left[0]] for row in common]
    right_vals = [row[right[0]] for row in common]
    ra = _average_ranks(left_vals, left[3])
    rb = _average_ranks(right_vals, right[3])
    rho = _spearman(ra, rb)
    reversals, ties = 0, 0
    for i, j in combinations(range(n), 2):
        a, b = ra[i] - ra[j], rb[i] - rb[j]
        if math.isclose(a, 0.0) or math.isclose(b, 0.0):
            ties += 1
        elif a * b < 0:
            reversals += 1
    positions_a = _competition_rank(left_vals, left[3])
    positions_b = _competition_rank(right_vals, right[3])
    equal = sum(a == b for a, b in zip(positions_a, positions_b))
    return {"left": left[1], "right": right[1], "n": n, "rho": rho,
            "reversals": reversals, "ties": ties, "pairs": n * (n - 1) // 2,
            "equal_ranks": equal,
            "status": ("Рейтинг не визначений через однакові оцінки" if rho is None
                       else "Повна відповідність порядку" if reversals == 0 and ties == 0
                       else "Є розбіжності / однакові місця")}


def compare_snapshots(source, result):
    """Build display-safe descriptive analysis; all data come from one immutable run.

    Missing measures do not get estimated. Every pair is computed on the same
    set of students with available observations for both methods.
    """
    if not isinstance(result, dict) or not isinstance(result.get("students"), list):
        raise ValueError("Збережений аналіз не містить коректного списку результатів студентів.")
    records = result["students"]
    if len(records) < 2:
        raise ValueError("Для порівняння методів потрібні дані щонайменше двох студентів.")
    if len(records) > 500:
        raise ValueError("Аналітика підтримує не більше 500 студентів в одному аналізі.")
    rows = []
    for i, record in enumerate(records):
        if not isinstance(record, dict):
            raise ValueError("Некоректний запис студента у збереженому аналізі.")
        name = str(record.get("name") or f"Студент {i + 1}")[:140]
        row = {"name": name, "ordinal": i + 1}
        for key, _label, source_key, _reverse, limit in METHODS:
            row[key] = _number(record.get(source_key), limit)
        rows.append(row)
    available = []
    for key, label, source_key, reverse, limit in METHODS:
        indexes = [i for i, row in enumerate(rows) if row[key] is not None]
        if not indexes:
            continue
        ranks = _competition_rank([rows[i][key] for i in indexes], reverse)
        for index, rank in zip(indexes, ranks):
            rows[index][key + "_rank"] = rank
        leaders = [rows[i]["name"] for i in indexes if rows[i][key + "_rank"] == 1]
        available.append({"key": key, "label": label, "count": len(indexes),
                          "leaders": leaders, "leader_text": ", ".join(leaders[:4]) + ("…" if len(leaders) > 4 else "")})
    for row in rows:
        for key, _, _, _, _ in METHODS:
            row.setdefault(key + "_rank", None)
        valid_ranks = [row[key + "_rank"] for key, _, _, _, _ in METHODS if row[key + "_rank"] is not None]
        row["spread"] = max(valid_ranks) - min(valid_ranks) if len(valid_ranks) >= 2 else None
        row["different"] = row["spread"] is not None and row["spread"] > 0
    pairs = [_pair_report(rows, i, j) for i, j in combinations(range(3), 2)]
    usable = [p for p in pairs if p["rho"] is not None]
    ahp = result.get("ahp") or {}
    cr = _number(ahp.get("cr"), 1e5) if isinstance(ahp, dict) else None
    ahp_ok = bool(ahp.get("is_consistent")) if isinstance(ahp, dict) else False
    discrepancy_rows = sorted((r for r in rows if r["different"]),
                              key=lambda r: (-r["spread"], r["ordinal"]))
    complete = sum(1 for r in rows if all(r[k] is not None for k, *_ in METHODS))
    warnings = []
    if cr is not None and not ahp_ok:
        warnings.append("Матриця AHP не пройшла перевірку узгодженості; порівняння рейтингів слід трактувати обережно.")
    if complete != len(rows):
        warnings.append("Частина показників відсутня: порівняння для кожної пари розраховано тільки за спільними даними, без відновлення значень.")
    if len(rows) < 6:
        warnings.append("Мала вибірка: описова кореляція рейтингів може істотно змінюватися при додаванні студентів; статистичної значущості не оцінюємо.")
    if any(p["rho"] is None for p in pairs):
        warnings.append("Кореляція окремих пар не визначена через нестачу даних або відсутність варіації місць.")
    all_agree = (len(usable) == 3 and complete == len(rows)
                 and not any(p["reversals"] or p["ties"] for p in usable))
    if all_agree:
        conclusion = "Усі три показники формують однаковий порядок для студентів зі спільними даними."
    elif usable and any(p["reversals"] > 0 for p in usable):
        conclusion = "Між окремими методами виявлено перестановки студентів. Порівняйте вихідні критерії та ваги AHP для інтерпретації."
    elif usable:
        conclusion = "Пари методів не демонструють протилежних порядків серед спільних спостережень, але можливі однакові місця або неповні дані."
    else:
        conclusion = "Поки недостатньо порівнюваних даних для висновку про узгодженість рейтингів."
    return {
        "rows": rows, "methods": available, "pairs": pairs,
        "discrepancies": discrepancy_rows[:40], "discrepancy_count": len(discrepancy_rows),
        "complete_count": complete, "count": len(rows), "ahp_cr": cr, "ahp_ok": ahp_ok,
        "warnings": warnings, "conclusion": conclusion,
        "all_agree": all_agree,
        "chart_data": [{"name": r["name"], "index": r["index_rank"],
                        "topsis": r["topsis_rank"], "vikor": r["vikor_rank"]} for r in rows[:25]],
        "chart_truncated": len(rows) > 25,
    }

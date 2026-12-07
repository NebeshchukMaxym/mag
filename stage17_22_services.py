"""Stages 17–22: math and reproducible analytics. No UI side effects."""
import math
from statistics import mean, median
from .decision_methods import ahp_priority, DecisionError
from .comparison_service import compare_snapshots


def geometric_ahp(matrices):
    """AIJ (aggregation of individual judgments), equal expert influence.

    Geometric mean of reciprocal pairwise comparisons, then principal eigenvector.
    Reject inconsistent individual input instead of silently mixing unreliable scores.
    """
    if len(matrices) < 2:
        raise ValueError('Для колективного AHP потрібні щонайменше дві матриці експертів.')
    individuals = [ahp_priority(a) for a in matrices]
    if any(not r.is_consistent for r in individuals):
        raise ValueError('Спочатку виправте матриці експертів із CR > 0,10.')
    n = len(individuals[0].matrix)
    if any(len(r.matrix) != n for r in individuals):
        raise ValueError('Експерти повинні оцінити однаковий набір критеріїв.')
    aggregate = [[1.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            value = math.exp(sum(math.log(r.matrix[i][j]) for r in individuals) / len(individuals))
            aggregate[i][j] = value
            aggregate[j][i] = 1 / value
    overall = ahp_priority(aggregate)
    return {'matrix': aggregate, 'weights': overall.weights,
            'cr': overall.cr, 'consistent': overall.is_consistent,
            'experts': [{'weights': p.weights, 'cr': p.cr} for p in individuals]}


def normalized_value(value, criterion):
    lo, hi = float(criterion.minimum), float(criterion.maximum)
    v = float(value)
    if not math.isfinite(v) or not lo <= v <= hi or lo >= hi:
        raise ValueError('Значення критерію виходить за межі шкали.')
    return ((v - lo) / (hi - lo) if criterion.direction == 'benefit'
            else (hi - v) / (hi - lo))


def area_report(profile, students):
    """Tree-aware descriptive report; a parent includes all descendant criteria.

    Each criterion can be mapped to only one leaf/area; no double counting.
    No AHP weights are inferred for the hierarchy (equal within-area weighting).
    """
    areas = list(profile.competency_areas.select_related('parent').prefetch_related('criterion_links__criterion'))
    direct = {a.pk: [link.criterion for link in a.criterion_links.all()] for a in areas}
    children = {}
    for a in areas:
        children.setdefault(a.parent_id, []).append(a.pk)
    all_mapped = set()
    def collect(area_id, visited=None):
        visited = set(visited or [])
        if area_id in visited:  # additional protection for accidentally corrupt historic DBs
            raise ValueError('Виявлено цикл в ієрархії компетенцій.')
        visited.add(area_id)
        found = {c.pk: c for c in direct[area_id]}
        for child_id in children.get(area_id, []):
            for c in collect(child_id, visited):
                found[c.pk] = c
        return list(found.values())
    result = []
    for area in areas:
        criteria = collect(area.pk)
        all_mapped.update(c.pk for c in criteria)
        student_rows = []
        for stu in students:
            values = stu['score_map']
            found = [normalized_value(values[c.pk], c) for c in criteria if c.pk in values]
            student_rows.append({'name': stu['name'], 'value': round(100 * mean(found), 2)
                                 if criteria and len(found) == len(criteria) else None})
        result.append({'area': area, 'criteria': criteria, 'students': student_rows,
                       'parent_name': area.parent.name if area.parent_id else '—'})
    return result, [c for c in profile.criteria.all() if c.pk not in all_mapped]


def item_quality(questions, attempts):
    """Facility and corrected item-rest Pearson correlation. KR-20 only for
    dichotomous questions, enough attempts, nonzero total-score sample variance.
    Descriptive pilot statistics, not a validated psychometric scale.
    """
    questions, attempts = list(questions), list(attempts)
    n, k = len(attempts), len(questions)
    rows = []
    vectors = []
    for attempt in attempts:
        vectors.append([int(str(attempt.answers.get(str(q.pk), '')) == str(q.correct_index))
                        for q in questions])
    totals = [sum(row) for row in vectors]
    for j, q in enumerate(questions):
        flags = [row[j] for row in vectors]
        p = sum(flags) / n if n else None
        rest = [totals[i] - flags[i] for i in range(n)]
        correlation = None
        if n >= 5 and len(set(flags)) > 1 and len(set(rest)) > 1:
            mu_x, mu_y = mean(flags), mean(rest)
            numerator = sum((flags[i] - mu_x) * (rest[i] - mu_y) for i in range(n))
            dx = math.sqrt(sum((x - mu_x)**2 for x in flags))
            dy = math.sqrt(sum((y - mu_y)**2 for y in rest))
            if dx * dy > 1e-12:
                correlation = round(numerator / (dx * dy), 3)
        rows.append({'question': q, 'facility': round(p * 100, 1) if p is not None else None,
                     'point_biserial': correlation, 'correct': sum(flags), 'attempts': n})
    kr20 = None
    if n >= 5 and k >= 2:
        total_mean = mean(totals)
        variance = sum((x - total_mean) ** 2 for x in totals) / n
        if variance > 1e-12:
            pq = sum((sum(v[j] for v in vectors) / n) *
                     (1 - sum(v[j] for v in vectors) / n) for j in range(k))
            kr20 = round((k / (k - 1)) * (1 - pq / variance), 3)
    return {'questions': rows, 'attempts': n, 'count': k, 'kr20': kr20,
            'warning': ('Статистика попередня: менше 5 спроб.' if n < 5
                        else 'KR-20 не визначений для цього набору результатів.' if kr20 is None
                        else 'Описові показники не доводять валідність тесту.')}


def fixed_scale_group_comparison(criteria, weights, groups_data):
    """Group means on identical criterion scales and a single fixed weight set.
    Accepts student rows with complete score vectors, not stored TOPSIS scores.
    """
    if len(criteria) != len(weights) or not weights or any(w < 0 for w in weights):
        raise ValueError('Потрібні однакові критерії та невід’ємні ваги.')
    s = sum(weights)
    if not s:
        raise ValueError('Ваги не можуть бути нульовими.')
    result = []
    for group, students in groups_data:
        indexes, attainment = [], []
        for record in students:
            fractions = [normalized_value(record['scores'][j], c) for j, c in enumerate(criteria)]
            indexes.append(100 * sum(weights[j] * fractions[j] for j in range(len(criteria))) / s)
            targets = [((record['scores'][j] >= float(c.target)) if c.direction == 'benefit'
                        else (record['scores'][j] <= float(c.target)))
                       for j, c in enumerate(criteria) if c.target is not None]
            if targets:
                attainment.append(all(targets))
        result.append({'group': group, 'n': len(indexes),
                       'mean': round(mean(indexes), 2) if indexes else None,
                       'median': round(median(indexes), 2) if indexes else None,
                       'target_pct': round(100 * mean(attainment), 1) if attainment else None})
    return result

"""Stage 16: deterministic weight-robustness experiment from one frozen analysis.

Fixed perturbation: +/-10% of each AHP weight followed by normalization.
No fabricated students or p-values; no DB writes; metrics are descriptive.
"""
from math import isfinite
from .decision_methods import topsis, vikor, DecisionError
from .comparison_service import _spearman


def _validated(source, result):
    try:
        criteria = source['criteria']
        students = source['students']
        weights = [float(w['value']) for w in result['weights']]
        matrix = [[float(x) for x in r['scores']] for r in students]
        directions = [c['direction'] for c in criteria]
        v = float(source['v'])
        if len(criteria) != len(weights) or len(students) > 1000:
            raise ValueError
        if any(not isfinite(w) or w < 0 for w in weights):
            raise ValueError
        if any(not isfinite(x) for row in matrix for x in row):
            raise ValueError
        # This is an explicit experiment limit for predictable UI response time.
        if len(students) < 2 or len(criteria) < 2 or len(criteria) > 10:
            raise ValueError
    except (KeyError, TypeError, ValueError, OverflowError, IndexError) as exc:
        raise ValueError('Збережений аналіз не містить придатних вхідних даних.') from exc
    return criteria, students, weights, matrix, directions, v


def experiment_report(source, result, variation=0.10):
    criteria, students, weights, matrix, directions, v = _validated(source, result)
    try:
        baseline_t = topsis(matrix, weights, directions)
        baseline_v = vikor(matrix, weights, directions, v)
    except DecisionError as exc:
        raise ValueError(str(exc)) from exc
    scenarios = []
    for j, criterion in enumerate(criteria):
        for multiplier, label in ((1 - variation, '−10%'), (1 + variation, '+10%')):
            changed = list(weights)
            changed[j] *= multiplier
            total = sum(changed)
            if total <= 0:
                continue
            changed = [w / total for w in changed]
            t = topsis(matrix, changed, directions)
            k = vikor(matrix, changed, directions, v)
            top_t = set(i for i, x in enumerate(t.ranks) if x == 1)
            top_v = set(i for i, x in enumerate(k.ranks) if x == 1)
            orig_t = set(i for i, x in enumerate(baseline_t.ranks) if x == 1)
            orig_v = set(i for i, x in enumerate(baseline_v.ranks) if x == 1)
            scenarios.append({
                'criterion': criterion['name'], 'change': label,
                'topsis_same_leader': top_t == orig_t,
                'vikor_same_leader': top_v == orig_v,
                'topsis_rho': _spearman(baseline_t.ranks, t.ranks),
                'vikor_rho': _spearman(baseline_v.ranks, k.ranks),
                'topsis_changed': sum(a != b for a, b in zip(baseline_t.ranks, t.ranks)),
                'vikor_changed': sum(a != b for a, b in zip(baseline_v.ranks, k.ranks)),
            })
    return {
        'scenarios': scenarios,
        'n': len(students), 'criteria_count': len(criteria),
        'topsis_stable': sum(x['topsis_same_leader'] for x in scenarios),
        'vikor_stable': sum(x['vikor_same_leader'] for x in scenarios),
        'total': len(scenarios),
        'baseline_topsis': baseline_t.ranks,
        'baseline_vikor': baseline_v.ranks,
        'warnings': ['Аналіз є сценарним, а не статистичною перевіркою значущості.',
                     'Зміна однієї ваги нормалізується разом з іншими вагами.'],
    }

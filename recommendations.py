"""Пояснювані рекомендації за цільовими порогами, без особистісних висновків.

Відносні рейтинги TOPSIS/VIKOR НЕ визначають абсолютне досягнення порогу.
"""
from __future__ import annotations


def _advice(name: str) -> str:
    lower = name.casefold()
    if any(word in lower for word in ("час", "швидк", "триваліст")):
        return "Виконати аналогічні завдання за однакових умов, проаналізувати витрати часу й повторно виміряти показник."
    if any(word in lower for word in ("практ", "навич", "програмув", "код", "алгоритм")):
        return "Виконати додаткові практичні вправи, розібрати помилки з викладачем і пройти повторне оцінювання."
    if any(word in lower for word in ("знан", "теор", "тест")):
        return "Повторити теми, у яких були помилки, та виконати контрольний тест для перевірки прогресу."
    if any(word in lower for word in ("якіст", "точн")):
        return "Перевірити завдання за рубрикою якості, виправити типові помилки й повторити контрольну вправу."
    return "Узгодити з викладачем конкретне тренувальне завдання й дату повторної перевірки."


def make_recommendations(criteria, values, weights):
    """Повертає ранжований список відхилень і явний стан порогів.

    Важливість = нормований розрив до порогу * вагу AHP.
    Це правило пріоритизації, а не медична/психологічна оцінка студента.
    """
    if len(criteria) != len(values) or len(criteria) != len(weights):
        raise ValueError("Кількість критеріїв, оцінок і ваг повинна збігатися.")
    items = []
    configured = 0
    for criterion, raw, weight in zip(criteria, values, weights):
        if criterion.target is None:
            continue
        configured += 1
        actual = float(raw)
        target = float(criterion.target)
        if criterion.direction == "benefit":
            gap = max(0.0, target - actual)
            action = "підвищити"
        elif criterion.direction == "cost":
            gap = max(0.0, actual - target)
            action = "зменшити"
        else:
            raise ValueError("Невідомий напрям критерію.")
        if gap <= 1e-9:
            continue
        scale = float(criterion.maximum) - float(criterion.minimum)
        priority = float(weight) * gap / scale if scale > 0 else 0.0
        unit = criterion.unit
        items.append({
            "criterion": criterion.name,
            "actual": round(actual, 2),
            "target": round(target, 2),
            "gap": round(gap, 2),
            "unit": unit,
            "priority": round(priority, 8),
            "description": (
                f"{criterion.name}: поточне значення {actual:g} {unit}, "
                f"ціль {target:g} {unit}. Потрібно {action} показник на {gap:g} {unit}. "
                + _advice(criterion.name)
            ),
        })
    items.sort(key=lambda item: (-item["priority"], item["criterion"].casefold()))
    if configured == 0:
        status = "no_targets"
        message = "Для профілю не задано цільових порогів — висновок про їх досягнення зробити неможливо."
    elif items:
        status = "needs_improvement"
        message = (f"Цільові пороги налаштовані для {configured} з {len(criteria)} критеріїв. "
                   f"Потребують уваги: {len(items)}. Рекомендації впорядковано за вагою і відносним відхиленням.")
    elif configured < len(criteria):
        status = "partial_targets"
        message = "Усі задані пороги досягнуто, але частина критеріїв не має цільових значень."
    else:
        status = "achieved"
        message = "Усі визначені цільові пороги досягнуто."
    return {"items": items, "summary": {"status": status, "message": message,
                                         "targets_configured": configured,
                                         "criteria_total": len(criteria)}}

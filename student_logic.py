"""Pure math and conservative matching for the student portal."""


def own_analysis_row(result_snapshot, student_id):
    """Return only an outcome whose explicit stable student_id matches.

    Never infer identity from names, positions, or the course description.
    """
    try:
        requested_id = int(student_id)
    except (TypeError, ValueError):
        return None
    if requested_id < 1 or isinstance(student_id, bool):
        return None
    rows = result_snapshot.get("students", [])
    if not isinstance(rows, list):
        return None
    for item in rows:
        if not isinstance(item, dict):
            continue
        observed_id = item.get("student_id")
        if isinstance(observed_id, bool):
            continue
        try:
            numeric_id = int(observed_id)
        except (TypeError, ValueError):
            continue
        if numeric_id == requested_id and str(observed_id).strip() == str(requested_id):
            return item
    return None


def normalized_progress(actual, minimum, maximum, direction):
    """Map a criterion to 0..100% where higher indicates a preferred raw value."""
    lo, hi = float(minimum), float(maximum)
    if hi <= lo:
        raise ValueError("Incorrect criterion scale")
    value = float(actual)
    if direction == "benefit":
        score = (value-lo)/(hi-lo)*100
    elif direction == "cost":
        score = (hi-value)/(hi-lo)*100
    else:
        raise ValueError("Unknown direction")
    return round(max(0, min(100, score)), 2)

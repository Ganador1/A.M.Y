"""Check the quantitative portion of a bounded ML session conclusion."""
import math


def check_ml_summary(thought, final, cited_final):
    expected = final.get("quantitative_summary", {}) if isinstance(final, dict) else {}
    actual = thought.get("quantitative_summary")
    errors = []
    incomplete = isinstance(final, dict) and final.get('status') == 'incomplete'
    if not cited_final:
        errors.append("Cite the actual native completed or incomplete terminal receipt; use status after an interrupted operation")
    if not expected or not isinstance(actual, dict) or set(actual) != set(expected):
        errors.append("Include top-level quantitative_summary with exactly the fields returned by the terminal tool result")
    else:
        for key, value in expected.items():
            if type(value) in (int, float):
                candidate = actual[key]
                tolerance = 0.0001 if key.endswith("_pp") else 0.000001
                if type(candidate) not in (int, float) or not math.isfinite(candidate) or abs(candidate - value) > tolerance:
                    errors.append("Measured quantitative_summary mismatch: " + key)
            elif type(actual[key]) is not type(value) or actual[key] != value:
                errors.append("Measured quantitative_summary mismatch: " + key)
    return {"passed": not errors, "errors": errors,
            "research_status": "incomplete" if incomplete else "completed" if final else "not_terminal",
            "scope": "Final receipt citation and structured measured comparisons; arbitrary prose and causal claims remain unverified"}

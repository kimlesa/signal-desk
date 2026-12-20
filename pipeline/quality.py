from app.model import LABELS, predict


def evaluate(model, cases):
    from sklearn.metrics import accuracy_score, confusion_matrix, f1_score

    rows = []
    for case in cases:
        try:
            result = predict(model, case["text"])
            actual = result["category"]
            confidence = result["confidence"]
        except ValueError:
            actual, confidence = "invalid", None
        rows.append({"id": case["id"], "category": case["category"],
                     "expected": case["expected"], "actual": actual,
                     "confidence": confidence, "correct": actual == case["expected"]})

    valid = [r for r in rows if r["expected"] != "invalid"]
    invalid = [r for r in rows if r["expected"] == "invalid"]
    expected = [r["expected"] for r in valid]
    actual = [r["actual"] for r in valid]
    return {
        "accuracy": float(accuracy_score(expected, actual)),
        "macro_f1": float(f1_score(expected, actual, labels=LABELS, average="macro")),
        "invalid_rejection": sum(r["correct"] for r in invalid) / len(invalid),
        "valid_count": len(valid),
        "invalid_count": len(invalid),
        "labels": LABELS,
        "confusion_matrix": confusion_matrix(expected, actual, labels=LABELS).tolist(),
        "cases": rows,
    }


def gate(report, policy):
    checks = {
        "accuracy": report["accuracy"] >= policy["min_accuracy"],
        "invalid_rejection": report["invalid_rejection"] >= policy["min_invalid_rejection"],
        "valid_count": report["valid_count"] >= policy["min_valid_cases"],
        "invalid_count": report["invalid_count"] >= policy["min_invalid_cases"],
    }
    return {"passed": all(checks.values()), "checks": checks}

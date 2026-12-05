from src.domain.common import max_severity, normalize_severity, severity_from_score


def test_severity_helpers():
    assert normalize_severity("Critical") == "critical"
    assert normalize_severity("4") == "critical" and normalize_severity("0") == "info"
    assert normalize_severity("Informational") == "info"
    assert normalize_severity(None) == "info"
    assert [severity_from_score(s) for s in (0, 3.9, 4.0, 6.9, 7.0, 8.9, 9.0)] == [
        "info",
        "low",
        "medium",
        "medium",
        "high",
        "high",
        "critical",
    ]
    assert max_severity(["low", None, "high", "medium"]) == "high"

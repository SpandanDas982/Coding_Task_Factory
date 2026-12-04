import base64
import json
import zlib

from factory.b4.analyzer import parse_coverage_json
from factory.pipeline import _decode_coverage_idx


def test_coverage_idx_round_trip_preserves_multiple_tests_per_line() -> None:
    raw_cov = {
        "files": {
            "tinydb/table.py": {
                "contexts": {
                    "42": [
                        "tests/test_tables.py::test_insert|setup",
                        "tests/test_tables.py::test_insert|run",
                        "tests/test_tables.py::test_update|run",
                        "tests/test_tinydb.py::test_search|run",
                        "tests/test_tables.py::test_insert|teardown",
                    ],
                    "43": [
                        "tests/test_tables.py::test_update|run",
                        "tests/test_tinydb.py::test_search|run",
                    ],
                    "44": [""],
                }
            },
            "tests/test_tables.py": {
                "contexts": {"10": ["tests/test_tables.py::test_insert|run"]}
            },
        }
    }

    f = {
        k: {
            ln: sorted(
                {t.split("|")[0] for t in ns if t and ("|run" in t or "|" not in t)}
            )
            for ln, ns in v.get("contexts", {}).items()
            if ns and ns != [""]
        }
        for k, v in raw_cov.get("files", {}).items()
        if not k.startswith("tests/")
    }
    tests = sorted({t for c in f.values() for ns in c.values() for t in ns})
    idx = {t: i for i, t in enumerate(tests)}
    sets = sorted({tuple(idx[t] for t in ns) for c in f.values() for ns in c.values() if ns})
    s_idx = {s: i for i, s in enumerate(sets)}
    files_map = {
        k: {ln: s_idx[tuple(idx[t] for t in ns)] for ln, ns in c.items() if ns}
        for k, c in f.items()
    }
    encoded = base64.b64encode(
        zlib.compress(
            json.dumps(
                {"T": tests, "S": [list(s) for s in sets], "F": files_map},
                separators=(",", ":"),
            ).encode(),
            9,
        )
    ).decode()

    decoded_json = _decode_coverage_idx(encoded)
    cov_map = parse_coverage_json(decoded_json)

    assert "tests/test_tables.py" not in cov_map
    assert cov_map["tinydb/table.py"][42] == [
        "tests/test_tables.py::test_insert",
        "tests/test_tables.py::test_update",
        "tests/test_tinydb.py::test_search",
    ]
    assert cov_map["tinydb/table.py"][43] == [
        "tests/test_tables.py::test_update",
        "tests/test_tinydb.py::test_search",
    ]
    assert 44 not in cov_map["tinydb/table.py"]

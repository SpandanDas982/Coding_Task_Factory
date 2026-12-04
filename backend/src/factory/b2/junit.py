"""JUnit XML parser for normalizing pytest outcomes."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from factory.b0.errors import SandboxInfraError


def parse_junit_xml(xml_text: str, *, strict: bool = False) -> dict[str, str]:
    """Parse JUnit XML into a mapping of test_id -> 'passed' | 'failed' | 'error' | 'skipped'."""
    if not xml_text.strip():
        return {}
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise SandboxInfraError(f"Malformed JUnit XML: {exc}") from exc

    if root.tag not in ("testsuite", "testsuites"):
        raise SandboxInfraError(f"Unexpected JUnit XML root tag: {root.tag!r}")

    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    declared_tests = sum(int(s.attrib["tests"]) for s in suites if "tests" in s.attrib and s.attrib["tests"].isdigit())
    has_tests_attr = any("tests" in s.attrib for s in suites)
    declared_err_fail = sum(
        int(s.attrib.get("errors", "0") or 0) + int(s.attrib.get("failures", "0") or 0)
        for s in suites
        if (s.attrib.get("errors", "0").isdigit() and s.attrib.get("failures", "0").isdigit())
    )

    _SEVERITY = {"passed": 0, "skipped": 1, "failed": 2, "error": 3}
    outcomes: dict[str, str] = {}
    case_count = 0
    for case in root.iter("testcase"):
        case_count += 1
        classname = case.attrib.get("classname", "").strip()
        name = case.attrib.get("name", "").strip()
        test_id = f"{classname}::{name}" if classname else name
        if not test_id:
            raise SandboxInfraError("Unnamed testcase in JUnit XML")
        if case.find("error") is not None:
            status = "error"
        elif case.find("failure") is not None:
            status = "failed"
        elif case.find("skipped") is not None:
            status = "skipped"
        else:
            status = "passed"
        if strict and test_id in outcomes:
            raise SandboxInfraError(f"Duplicate JUnit testcase ID: {test_id!r}")
        prev = outcomes.get(test_id)
        if prev is None or _SEVERITY[status] > _SEVERITY[prev]:
            outcomes[test_id] = status

    if has_tests_attr and declared_tests != case_count:
        raise SandboxInfraError(
            f"JUnit XML count mismatch: declared tests={declared_tests}, parsed={case_count}"
        )
    if case_count == 0 and declared_err_fail > 0:
        raise SandboxInfraError(
            f"JUnit XML reported {declared_err_fail} suite error(s)/failure(s) with 0 testcases"
        )
    return outcomes

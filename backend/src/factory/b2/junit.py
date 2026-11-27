"""JUnit XML parser for normalizing pytest outcomes."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from factory.b0.errors import SandboxInfraError


def parse_junit_xml(xml_text: str) -> dict[str, str]:
    """Parse JUnit XML into a mapping of test_id -> 'passed' | 'failed' | 'error' | 'skipped'."""
    if not xml_text.strip():
        return {}
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise SandboxInfraError(f"Malformed JUnit XML: {exc}") from exc

    outcomes: dict[str, str] = {}
    for case in root.iter("testcase"):
        classname = case.attrib.get("classname", "").strip()
        name = case.attrib.get("name", "").strip()
        test_id = f"{classname}::{name}" if classname else name
        if not test_id:
            continue
        if case.find("failure") is not None:
            outcomes[test_id] = "failed"
        elif case.find("error") is not None:
            outcomes[test_id] = "error"
        elif case.find("skipped") is not None:
            outcomes[test_id] = "skipped"
        else:
            outcomes[test_id] = "passed"
    return outcomes

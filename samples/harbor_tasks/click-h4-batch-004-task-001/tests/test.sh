#!/usr/bin/env bash
set -uo pipefail
mkdir -p /logs/verifier
cd /app

mkdir -p "$(dirname 'tests/test_generated.py')"
cat <<'__CTF_TEST_EOF__' > 'tests/test_generated.py'
import pytest

from click import Command, Context
from click.globals import get_current_context, pop_context, push_context


@pytest.fixture(autouse=True)
def _clear_current_context():
    while get_current_context(silent=True) is not None:
        pop_context()
    yield
    while get_current_context(silent=True) is not None:
        pop_context()


def test_storage_none_silent_true_returns_none():
    assert get_current_context(storage=lambda: None, silent=True) is None


def test_storage_none_silent_false_raises_runtime_error():
    with pytest.raises(RuntimeError):
        get_current_context(storage=lambda: None, silent=False)


def test_storage_returning_context_returns_that_context():
    ctx = Context(Command('test'))
    assert get_current_context(storage=lambda: ctx) is ctx


def test_storage_can_be_passed_as_second_positional_argument():
    ctx = Context(Command('test'))
    assert get_current_context(False, lambda: ctx) is ctx


def test_storage_takes_precedence_over_thread_local_context_when_returning_none():
    thread_ctx = Context(Command('thread'))
    push_context(thread_ctx)
    assert get_current_context(storage=lambda: None, silent=True) is None


def test_storage_takes_precedence_over_thread_local_context_when_returning_context():
    thread_ctx = Context(Command('thread'))
    storage_ctx = Context(Command('storage'))
    push_context(thread_ctx)
    assert get_current_context(storage=lambda: storage_ctx) is storage_ctx


def test_without_storage_uses_thread_local_stack():
    ctx = Context(Command('test'))
    push_context(ctx)
    assert get_current_context() is ctx


def test_without_storage_silent_true_returns_none_when_no_context():
    assert get_current_context(silent=True) is None


def test_without_storage_silent_false_raises_when_no_context():
    with pytest.raises(RuntimeError):
        get_current_context(silent=False)


def test_existing_push_and_pop_context_helpers_still_work():
    ctx = Context(Command('test'))
    push_context(ctx)
    assert get_current_context() is ctx
    pop_context()
    assert get_current_context(silent=True) is None
__CTF_TEST_EOF__

REGRESSION_RC=0
pytest -q --ignore='tests/test_generated.py' --junitxml=/logs/verifier/regression_junit.xml > /logs/verifier/regression.log 2>&1 || REGRESSION_RC=$?
P2P_RC=0
pytest -q 'tests/test_generated.py' -k 'test_without_storage_uses_thread_local_stack or test_without_storage_silent_true_returns_none_when_no_context or test_without_storage_silent_false_raises_when_no_context or test_existing_push_and_pop_context_helpers_still_work' --junitxml=/logs/verifier/p2p_junit.xml >> /logs/verifier/regression.log 2>&1 || P2P_RC=$?
FEATURE_RC=0
pytest -q 'tests/test_generated.py' -k 'not (test_without_storage_uses_thread_local_stack or test_without_storage_silent_true_returns_none_when_no_context or test_without_storage_silent_false_raises_when_no_context or test_existing_push_and_pop_context_helpers_still_work)' --junitxml=/logs/verifier/feature_junit.xml > /logs/verifier/feature.log 2>&1 || FEATURE_RC=$?
python3 - <<'__CTF_REWARD_PY__'
import json, xml.etree.ElementTree as ET
from pathlib import Path
reg_xml = Path('/logs/verifier/regression_junit.xml')
p2p_xml = Path('/logs/verifier/p2p_junit.xml')
feat_xml = Path('/logs/verifier/feature_junit.xml')
infra_error = (not reg_xml.is_file()) or (not p2p_xml.is_file()) or (not feat_xml.is_file())
reg_failed = 0
feat_total = 0
feat_passed = 0
if not infra_error:
    try:
        for rx in (reg_xml, p2p_xml):
            r_root = ET.parse(rx).getroot()
            for ts in r_root.iter('testsuite'):
                reg_failed += int(ts.attrib.get('failures', 0)) + int(ts.attrib.get('errors', 0))
        f_root = ET.parse(feat_xml).getroot()
        for ts in f_root.iter('testsuite'):
            t = int(ts.attrib.get('tests', 0))
            f = int(ts.attrib.get('failures', 0))
            e = int(ts.attrib.get('errors', 0))
            s = int(ts.attrib.get('skipped', 0))
            feat_total += t
            feat_passed += max(0, t - f - e - s)
    except Exception:
        infra_error = True
if infra_error or reg_failed > 0 or feat_total <= 0 or feat_passed <= 0:
    reward = 0.0
elif feat_passed >= feat_total:
    reward = 1.0
else:
    reward = round(feat_passed / feat_total, 4)
Path('/logs/verifier/reward.txt').write_text(f'{reward}\n', encoding='utf-8')
Path('/logs/verifier/verdict.json').write_text(json.dumps({
    'reward': reward,
    'infra_error': infra_error,
    'regression_failed': reg_failed,
    'feature_passed': feat_passed,
    'feature_total': feat_total,
}, indent=2), encoding='utf-8')
if infra_error:
    raise SystemExit(1)
__CTF_REWARD_PY__

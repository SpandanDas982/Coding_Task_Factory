#!/usr/bin/env bash
set -uo pipefail
mkdir -p /logs/verifier
cd /app

mkdir -p "$(dirname 'tests/test_generated.py')"
cat <<'__CTF_TEST_EOF__' > 'tests/test_generated.py'
import inspect

import pytest

import click
from click.decorators import pass_context
from click.globals import get_current_context
from click.testing import CliRunner


def test_pass_context_signature_includes_context_storage_parameter():
    sig = inspect.signature(pass_context)
    assert "context_storage" in sig.parameters
    assert sig.parameters["context_storage"].default is get_current_context


def test_pass_context_accepts_custom_context_storage_callable():
    marker = object()
    wrapped = pass_context(lambda ctx: ctx, context_storage=lambda: marker)
    assert wrapped() is marker


def test_pass_context_uses_custom_context_storage_when_invoked():
    marker = object()
    calls = []

    def storage():
        calls.append("called")
        return marker

    def original(ctx):
        return ctx

    wrapped = pass_context(original, context_storage=storage)
    assert wrapped() is marker
    assert calls == ["called"]


def test_pass_context_without_context_storage_uses_current_context():
    @click.command()
    @click.pass_context
    def cmd(ctx):
        assert ctx is get_current_context()

    result = CliRunner().invoke(cmd)
    assert result.exit_code == 0


def test_pass_obj_behavior_remains_unchanged():
    seen = []

    @click.command()
    @click.pass_obj
    def cmd(obj):
        seen.append(obj)

    obj = object()
    result = CliRunner().invoke(cmd, obj=obj)
    assert result.exit_code == 0
    assert seen == [obj]


def test_context_storage_returning_none_raises_type_error_when_invoked():
    wrapped = pass_context(lambda: None, context_storage=lambda: None)
    with pytest.raises(TypeError):
        wrapped()


def test_context_storage_returning_valid_context_object_is_accepted():
    ctx = click.Context(click.Command("test"))
    wrapped = pass_context(lambda ctx_arg: ctx_arg, context_storage=lambda: ctx)
    assert wrapped() is ctx


def test_pass_context_default_behaves_like_original_outside_context():
    wrapped = pass_context(lambda: None)
    with pytest.raises(RuntimeError):
        wrapped()
__CTF_TEST_EOF__

REGRESSION_RC=0
pytest -q --ignore='tests/test_generated.py' --junitxml=/logs/verifier/regression_junit.xml > /logs/verifier/regression.log 2>&1 || REGRESSION_RC=$?
P2P_RC=0
pytest -q 'tests/test_generated.py' -k 'test_pass_context_without_context_storage_uses_current_context or test_pass_obj_behavior_remains_unchanged or test_pass_context_default_behaves_like_original_outside_context' --junitxml=/logs/verifier/p2p_junit.xml >> /logs/verifier/regression.log 2>&1 || P2P_RC=$?
FEATURE_RC=0
pytest -q 'tests/test_generated.py' -k 'not (test_pass_context_without_context_storage_uses_current_context or test_pass_obj_behavior_remains_unchanged or test_pass_context_default_behaves_like_original_outside_context)' --junitxml=/logs/verifier/feature_junit.xml > /logs/verifier/feature.log 2>&1 || FEATURE_RC=$?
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

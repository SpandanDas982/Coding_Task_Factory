#!/usr/bin/env bash
set -uo pipefail
mkdir -p /logs/verifier
cd /app

mkdir -p "$(dirname 'tests/test_generated.py')"
cat <<'__CTF_TEST_EOF__' > 'tests/test_generated.py'
import inspect

import click
from click.decorators import make_pass_decorator
from click.testing import CliRunner


class _EnsureCreated:
    def __str__(self):
        return 'created'


def test_make_pass_decorator_accepts_context_storage_parameter():
    sig = inspect.signature(make_pass_decorator)
    assert 'context_storage' in sig.parameters
    param = sig.parameters['context_storage']
    assert param.default is None
    assert param.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD


def test_context_storage_parameter_has_callable_annotation():
    sig = inspect.signature(make_pass_decorator)
    annotation = str(sig.parameters['context_storage'].annotation)
    assert 'Callable' in annotation
    assert 'Context' in annotation


def test_make_pass_decorator_signature_preserves_existing_parameters_and_annotations():
    sig = inspect.signature(make_pass_decorator)
    params = list(sig.parameters.values())
    assert [p.name for p in params] == ['object_type', 'ensure', 'context_storage']
    assert params[1].default is False
    assert params[2].default is None
    assert sig.return_annotation is not inspect.Signature.empty
    assert params[0].annotation is not inspect.Signature.empty
    assert params[1].annotation is not inspect.Signature.empty
    assert params[2].annotation is not inspect.Signature.empty


def test_custom_context_storage_used_instead_of_find_object():
    decorator = make_pass_decorator(str, context_storage=lambda ctx: 'custom')

    @click.command()
    @decorator
    def cmd(obj):
        click.echo(obj)

    runner = CliRunner()
    result = runner.invoke(cmd, obj='from-obj')
    assert result.exit_code == 0
    assert result.output.strip() == 'custom'


def test_custom_context_storage_used_instead_of_ensure_object():
    decorator = make_pass_decorator(str, ensure=True, context_storage=lambda ctx: 'custom')

    @click.command()
    @decorator
    def cmd(obj):
        click.echo(obj)

    runner = CliRunner()
    result = runner.invoke(cmd)
    assert result.exit_code == 0
    assert result.output.strip() == 'custom'


def test_default_behavior_without_context_storage_uses_find_object():
    decorator = make_pass_decorator(str)

    @click.command()
    @decorator
    def cmd(obj):
        click.echo(obj)

    runner = CliRunner()
    result = runner.invoke(cmd, obj='found')
    assert result.exit_code == 0
    assert result.output.strip() == 'found'


def test_default_behavior_without_context_storage_uses_ensure_object():
    decorator = make_pass_decorator(_EnsureCreated, ensure=True)

    @click.command()
    @decorator
    def cmd(obj):
        click.echo(str(obj))

    runner = CliRunner()
    result = runner.invoke(cmd)
    assert result.exit_code == 0
    assert result.output.strip() == 'created'


def test_default_behavior_without_context_storage_raises_when_object_missing():
    decorator = make_pass_decorator(str)

    @click.command()
    @decorator
    def cmd(obj):
        click.echo(obj)

    runner = CliRunner()
    result = runner.invoke(cmd)
    assert result.exit_code != 0
    assert isinstance(result.exception, RuntimeError)


def test_context_storage_returning_none_raises_runtime_error():
    decorator = make_pass_decorator(str, context_storage=lambda ctx: None)

    @click.command()
    @decorator
    def cmd(obj):
        click.echo(obj)

    runner = CliRunner()
    result = runner.invoke(cmd)
    assert result.exit_code != 0
    assert isinstance(result.exception, RuntimeError)


def test_context_storage_returning_custom_string_with_ensure_false_returns_custom():
    decorator = make_pass_decorator(str, ensure=False, context_storage=lambda ctx: 'custom')

    @click.command()
    @decorator
    def cmd(obj):
        click.echo(obj)

    runner = CliRunner()
    result = runner.invoke(cmd)
    assert result.exit_code == 0
    assert result.output.strip() == 'custom'


def test_context_storage_lambda_ctx_obj_is_valid():
    decorator = make_pass_decorator(str, context_storage=lambda ctx: ctx.obj)

    @click.command()
    @decorator
    def cmd(obj):
        click.echo(obj)

    runner = CliRunner()
    result = runner.invoke(cmd, obj='from-obj')
    assert result.exit_code == 0
    assert result.output.strip() == 'from-obj'


def test_context_storage_lambda_ctx_find_object_behaves_like_default():
    decorator = make_pass_decorator(str, context_storage=lambda ctx: ctx.find_object(str))

    @click.command()
    @decorator
    def cmd(obj):
        click.echo(obj)

    runner = CliRunner()
    result = runner.invoke(cmd, obj='found')
    assert result.exit_code == 0
    assert result.output.strip() == 'found'


def test_context_storage_receives_current_context_as_only_argument():
    received = []

    def storage(ctx):
        received.append(ctx)
        return 'x'

    decorator = make_pass_decorator(str, context_storage=storage)

    @click.command()
    @decorator
    def cmd(obj):
        click.echo(obj)

    runner = CliRunner()
    result = runner.invoke(cmd, obj='sentinel')
    assert result.exit_code == 0
    assert result.output.strip() == 'x'
    assert len(received) == 1
    ctx = received[0]
    assert isinstance(ctx, click.Context)
    assert ctx.obj == 'sentinel'
__CTF_TEST_EOF__

REGRESSION_RC=0
pytest -q --ignore='tests/test_generated.py' --junitxml=/logs/verifier/regression_junit.xml > /logs/verifier/regression.log 2>&1 || REGRESSION_RC=$?
P2P_RC=0
pytest -q 'tests/test_generated.py' -k 'test_default_behavior_without_context_storage_uses_find_object or test_default_behavior_without_context_storage_uses_ensure_object or test_default_behavior_without_context_storage_raises_when_object_missing' --junitxml=/logs/verifier/p2p_junit.xml >> /logs/verifier/regression.log 2>&1 || P2P_RC=$?
FEATURE_RC=0
pytest -q 'tests/test_generated.py' -k 'not (test_default_behavior_without_context_storage_uses_find_object or test_default_behavior_without_context_storage_uses_ensure_object or test_default_behavior_without_context_storage_raises_when_object_missing)' --junitxml=/logs/verifier/feature_junit.xml > /logs/verifier/feature.log 2>&1 || FEATURE_RC=$?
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

#!/usr/bin/env bash
set -uo pipefail
mkdir -p /logs/verifier
cd /app

mkdir -p "$(dirname 'tests/test_generated.py')"
cat <<'__CTF_TEST_EOF__' > 'tests/test_generated.py'
import inspect
import pytest
import click
from click.decorators import make_pass_decorator, pass_obj


def _make_context():
    return click.Context(click.Command('test'))


def test_pass_obj_storage_key_parameter_is_optional_str_default_obj():
    sig = inspect.signature(pass_obj)
    assert 'storage_key' in sig.parameters
    param = sig.parameters['storage_key']
    assert param.kind is inspect.Parameter.KEYWORD_ONLY
    assert param.default == 'obj'
    assert param.annotation in (str, 'str')


def test_pass_obj_uses_custom_storage_key_attribute():
    ctx = _make_context()
    sentinel = object()
    setattr(ctx, 'custom_key', sentinel)
    ctx.obj = object()

    def f(obj):
        return obj

    decorated = pass_obj(f, storage_key='custom_key')
    with ctx:
        assert decorated() is sentinel


def test_pass_obj_custom_storage_key_passes_arguments_and_kwargs():
    ctx = _make_context()
    sentinel = object()
    setattr(ctx, 'custom_key', sentinel)

    def f(obj, value, extra=0):
        return obj, value, extra

    decorated = pass_obj(f, storage_key='custom_key')
    with ctx:
        assert decorated(5, extra=7) == (sentinel, 5, 7)


def test_pass_obj_custom_storage_key_accepts_valid_callable_signature():
    ctx = _make_context()
    sentinel = object()
    setattr(ctx, 'custom_key', sentinel)

    def f(obj, *args, **kwargs):
        return obj, args, kwargs

    decorated = pass_obj(f, storage_key='custom_key')
    with ctx:
        assert decorated(1, 2, three=3) == (sentinel, (1, 2), {'three': 3})


def test_pass_obj_default_storage_key_uses_context_obj():
    ctx = _make_context()
    sentinel = object()
    ctx.obj = sentinel

    def f(obj):
        return obj

    decorated = pass_obj(f)
    with ctx:
        assert decorated() is sentinel


def test_pass_obj_storage_key_obj_matches_default_behavior():
    ctx = _make_context()
    sentinel = object()
    ctx.obj = sentinel

    def f(obj):
        return obj

    default_decorated = pass_obj(f)
    explicit_decorated = pass_obj(f, storage_key='obj')
    with ctx:
        assert default_decorated() is sentinel
        assert explicit_decorated() is sentinel


def test_pass_obj_storage_key_empty_string_retrieves_empty_attribute():
    ctx = _make_context()
    sentinel = object()
    setattr(ctx, '', sentinel)

    def f(obj):
        return obj

    decorated = pass_obj(f, storage_key='')
    with ctx:
        assert decorated() is sentinel


def test_pass_obj_storage_key_none_raises_type_error():
    ctx = _make_context()

    def f(obj):
        return obj

    with ctx:
        try:
            decorated = pass_obj(f, storage_key=None)
        except TypeError:
            return
        with pytest.raises(TypeError):
            decorated()


def test_pass_obj_signature_preserves_callable_and_return_annotations():
    sig = inspect.signature(pass_obj)
    assert 'f' in sig.parameters
    f_param = sig.parameters['f']
    assert f_param.kind in (
        inspect.Parameter.POSITIONAL_ONLY,
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
    )
    assert f_param.annotation is not inspect.Signature.empty
    assert sig.return_annotation is not inspect.Signature.empty
    required = [
        p.name for p in sig.parameters.values() if p.default is inspect.Signature.empty
    ]
    assert required == ['f']


def test_make_pass_decorator_unmodified_behavior():
    ctx = _make_context()

    class MyObject:
        pass

    instance = MyObject()
    ctx.obj = instance
    make_pass = make_pass_decorator(MyObject)

    @make_pass
    def f(obj):
        return obj

    with ctx:
        assert f() is instance
__CTF_TEST_EOF__

REGRESSION_RC=0
pytest -q --ignore='tests/test_generated.py' --junitxml=/logs/verifier/regression_junit.xml > /logs/verifier/regression.log 2>&1 || REGRESSION_RC=$?
P2P_RC=0
pytest -q 'tests/test_generated.py' -k 'test_pass_obj_default_storage_key_uses_context_obj or test_pass_obj_storage_key_none_raises_type_error or test_pass_obj_signature_preserves_callable_and_return_annotations or test_make_pass_decorator_unmodified_behavior' --junitxml=/logs/verifier/p2p_junit.xml >> /logs/verifier/regression.log 2>&1 || P2P_RC=$?
FEATURE_RC=0
pytest -q 'tests/test_generated.py' -k 'not (test_pass_obj_default_storage_key_uses_context_obj or test_pass_obj_storage_key_none_raises_type_error or test_pass_obj_signature_preserves_callable_and_return_annotations or test_make_pass_decorator_unmodified_behavior)' --junitxml=/logs/verifier/feature_junit.xml > /logs/verifier/feature.log 2>&1 || FEATURE_RC=$?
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

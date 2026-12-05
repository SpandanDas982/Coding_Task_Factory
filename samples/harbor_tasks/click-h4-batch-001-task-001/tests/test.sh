#!/usr/bin/env bash
set -uo pipefail
mkdir -p /logs/verifier
cd /app

mkdir -p "$(dirname 'tests/test_generated.py')"
cat <<'__CTF_TEST_EOF__' > 'tests/test_generated.py'
import importlib.util
import inspect
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = REPO_ROOT / "examples" / "aliases" / "aliases.py"

_spec = importlib.util.spec_from_file_location("aliases_example", MODULE_PATH)
_aliases_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_aliases_module)
Config = _aliases_module.Config


def _write_aliases_config(path, key, value):
    path.write_text(f"[aliases]\n{key} = {value}\n", encoding="utf-8")


def test_read_config_preserves_method_signature():
    sig = inspect.signature(Config.read_config)
    params = list(sig.parameters.values())
    assert [p.name for p in params] == ["self", "filename"]
    assert params[1].default is inspect.Parameter.empty


def test_read_config_uses_config_file_value_when_env_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("CLICK_FOO", raising=False)
    config_file = tmp_path / "valid.conf"
    _write_aliases_config(config_file, "foo", "file_value")
    config = Config()
    config.read_config(str(config_file))
    assert config.aliases["foo"] == "file_value"


def test_read_config_uses_environment_variable_when_present(tmp_path, monkeypatch):
    monkeypatch.setenv("CLICK_FOO", "env_value")
    config_file = tmp_path / "valid.conf"
    _write_aliases_config(config_file, "foo", "file_value")
    config = Config()
    config.read_config(str(config_file))
    assert config.aliases["foo"] == "env_value"


def test_read_config_nonexistent_file_leaves_aliases_unchanged(tmp_path, monkeypatch):
    monkeypatch.delenv("CLICK_FOO", raising=False)
    config = Config()
    config.aliases = {"existing": "value"}
    config.read_config(str(tmp_path / "nonexistent.conf"))
    assert config.aliases == {"existing": "value"}


def test_env_var_name_uses_uppercase_and_click_prefix(tmp_path, monkeypatch):
    monkeypatch.delenv("CLICK_FOO", raising=False)
    monkeypatch.setenv("click_foo", "lowercase_env_value")
    config_file = tmp_path / "valid.conf"
    _write_aliases_config(config_file, "foo", "file_value")
    config = Config()
    config.read_config(str(config_file))
    assert config.aliases["foo"] == "file_value"


def test_read_config_does_not_raise_when_env_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("CLICK_FOO", raising=False)
    config_file = tmp_path / "valid.conf"
    _write_aliases_config(config_file, "foo", "file_value")
    config = Config()
    config.read_config(str(config_file))
    assert config.aliases["foo"] == "file_value"
__CTF_TEST_EOF__

REGRESSION_RC=0
pytest -q --ignore='tests/test_generated.py' --junitxml=/logs/verifier/regression_junit.xml > /logs/verifier/regression.log 2>&1 || REGRESSION_RC=$?
FEATURE_RC=0
pytest -q 'tests/test_generated.py' --junitxml=/logs/verifier/feature_junit.xml > /logs/verifier/feature.log 2>&1 || FEATURE_RC=$?
python3 - <<'__CTF_REWARD_PY__'
import json, xml.etree.ElementTree as ET
from pathlib import Path
reg_xml = Path('/logs/verifier/regression_junit.xml')
feat_xml = Path('/logs/verifier/feature_junit.xml')
infra_error = (not reg_xml.is_file()) or (not feat_xml.is_file())
reg_failed = 0
feat_total = 0
feat_passed = 0
if not infra_error:
    try:
        r_root = ET.parse(reg_xml).getroot()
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

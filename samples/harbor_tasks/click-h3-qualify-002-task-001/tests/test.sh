#!/usr/bin/env bash
set -uo pipefail
mkdir -p /logs/verifier
cd /app

mkdir -p "$(dirname 'tests/test_generated.py')"
cat <<'__CTF_TEST_EOF__' > 'tests/test_generated.py'
import importlib.util
import inspect
import sys
from pathlib import Path

import pytest

MODULE_PATH = Path(__file__).resolve().parents[1] / "examples" / "aliases" / "aliases.py"
_spec = importlib.util.spec_from_file_location("aliases_under_test", MODULE_PATH)
assert _spec is not None
aliases_under_test = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = aliases_under_test
_spec.loader.exec_module(aliases_under_test)
Config = aliases_under_test.Config


def _write_config(path, lines):
    path.write_text(chr(10).join(lines), encoding="utf-8")
    return str(path)


def test_read_config_reads_aliases_from_file(tmp_path, monkeypatch):
    monkeypatch.delenv("ALIASES_FOO", raising=False)
    config = Config()
    filename = _write_config(tmp_path / "valid.conf", ["[aliases]", "foo = file_value", ""])
    config.read_config(filename)
    assert config.aliases["foo"] == "file_value"


def test_env_var_non_empty_overrides_file_value(tmp_path, monkeypatch):
    monkeypatch.setenv("ALIASES_FOO", "env_value")
    config = Config()
    filename = _write_config(tmp_path / "valid.conf", ["[aliases]", "foo = file_value", ""])
    config.read_config(filename)
    assert config.aliases["foo"] == "env_value"


def test_env_var_name_uses_uppercase_key_and_prefix(tmp_path, monkeypatch):
    monkeypatch.delenv("ALIASES_FOO", raising=False)
    monkeypatch.setenv("ALIASES_FOO", "uppercase_env_value")
    config = Config()
    filename = _write_config(tmp_path / "valid.conf", ["[aliases]", "foo = file_value", ""])
    config.read_config(filename)
    assert config.aliases["foo"] == "uppercase_env_value"


def test_empty_env_var_keeps_file_value(tmp_path, monkeypatch):
    monkeypatch.setenv("ALIASES_FOO", "")
    config = Config()
    filename = _write_config(tmp_path / "valid.conf", ["[aliases]", "foo = file_value", ""])
    config.read_config(filename)
    assert config.aliases["foo"] == "file_value"


def test_missing_env_var_keeps_file_value(tmp_path, monkeypatch):
    monkeypatch.delenv("ALIASES_FOO", raising=False)
    config = Config()
    filename = _write_config(tmp_path / "valid.conf", ["[aliases]", "foo = file_value", ""])
    config.read_config(filename)
    assert config.aliases["foo"] == "file_value"


def test_env_var_fallback_is_applied_per_alias_key(tmp_path, monkeypatch):
    monkeypatch.delenv("ALIASES_FOO", raising=False)
    monkeypatch.setenv("ALIASES_BAR", "env_bar")
    config = Config()
    filename = _write_config(
        tmp_path / "valid.conf",
        ["[aliases]", "foo = file_foo", "bar = file_bar", ""],
    )
    config.read_config(filename)
    assert config.aliases["foo"] == "file_foo"
    assert config.aliases["bar"] == "env_bar"


def test_nonexistent_config_file_leaves_aliases_unchanged(tmp_path, monkeypatch):
    monkeypatch.delenv("ALIASES_EXISTING", raising=False)
    config = Config()
    config.aliases = {"existing": "kept"}
    filename = tmp_path / "nonexistent.conf"
    config.read_config(str(filename))
    assert config.aliases == {"existing": "kept"}


def test_empty_aliases_section_leaves_aliases_unchanged(tmp_path, monkeypatch):
    monkeypatch.delenv("ALIASES_EXISTING", raising=False)
    config = Config()
    config.aliases = {"existing": "kept"}
    filename = _write_config(tmp_path / "valid.conf", ["[aliases]", ""])
    config.read_config(filename)
    assert config.aliases == {"existing": "kept"}


def test_read_config_signature_is_preserved():
    signature = inspect.signature(Config.read_config)
    parameters = list(signature.parameters.values())
    assert [parameter.name for parameter in parameters] == ["self", "filename"]
    assert parameters[1].default is inspect.Parameter.empty


def test_other_config_methods_are_still_available():
    assert callable(getattr(Config, "write_config", None))
__CTF_TEST_EOF__

REGRESSION_RC=0
pytest -q --ignore='tests/test_generated.py' --junitxml=/logs/verifier/regression_junit.xml > /logs/verifier/regression.log 2>&1 || REGRESSION_RC=$?
P2P_RC=0
pytest -q 'tests/test_generated.py' -k 'test_read_config_reads_aliases_from_file or test_missing_env_var_keeps_file_value or test_nonexistent_config_file_leaves_aliases_unchanged or test_empty_aliases_section_leaves_aliases_unchanged or test_read_config_signature_is_preserved or test_other_config_methods_are_still_available or test_empty_env_var_keeps_file_value' --junitxml=/logs/verifier/p2p_junit.xml >> /logs/verifier/regression.log 2>&1 || P2P_RC=$?
FEATURE_RC=0
pytest -q 'tests/test_generated.py' -k 'not (test_read_config_reads_aliases_from_file or test_missing_env_var_keeps_file_value or test_nonexistent_config_file_leaves_aliases_unchanged or test_empty_aliases_section_leaves_aliases_unchanged or test_read_config_signature_is_preserved or test_other_config_methods_are_still_available or test_empty_env_var_keeps_file_value)' --junitxml=/logs/verifier/feature_junit.xml > /logs/verifier/feature.log 2>&1 || FEATURE_RC=$?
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

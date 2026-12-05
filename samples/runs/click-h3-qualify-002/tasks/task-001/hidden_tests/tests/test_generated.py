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

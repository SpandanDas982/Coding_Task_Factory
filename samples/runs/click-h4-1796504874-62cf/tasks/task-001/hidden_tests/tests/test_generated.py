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

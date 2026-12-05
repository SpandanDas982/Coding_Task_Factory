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

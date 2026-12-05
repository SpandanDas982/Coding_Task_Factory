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

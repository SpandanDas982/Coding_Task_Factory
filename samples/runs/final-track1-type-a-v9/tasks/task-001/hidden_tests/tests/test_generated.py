import inspect

import pytest

from tinydb.queries import QueryInstance


def _always_true(value):
    return True


def test_init_signature_preserved():
    signature = inspect.signature(QueryInstance.__init__)
    parameters = list(signature.parameters.values())
    assert [parameter.name for parameter in parameters] == ['self', 'test', 'hashval']
    assert parameters[0].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert parameters[1].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert parameters[2].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert parameters[1].default is inspect.Parameter.empty
    assert parameters[2].default is inspect.Parameter.empty
    assert parameters[1].annotation is not inspect.Parameter.empty
    assert parameters[2].annotation is not inspect.Parameter.empty
    assert signature.return_annotation is inspect.Signature.empty


def test_init_assigns_test_callable():
    def predicate(value):
        return value.get('active') is True

    instance = QueryInstance(predicate, None)
    assert instance._test is predicate


def test_init_keeps_hashable_tuple_hashval():
    instance = QueryInstance(_always_true, (1, 2, 3))
    assert instance._hash == (1, 2, 3)


def test_init_sets_hash_to_none_when_hashval_none():
    instance = QueryInstance(_always_true, None)
    assert instance._hash is None


def test_init_sets_hash_to_none_for_unhashable_list_hashval():
    instance = QueryInstance(_always_true, [1, 2, 3])
    assert instance._hash is None


def test_init_sets_hash_to_none_for_tuple_containing_unhashable_list():
    instance = QueryInstance(_always_true, (1, [2, 3]))
    assert instance._hash is None


def test_init_returns_none():
    instance = QueryInstance(_always_true, None)
    assert instance.__init__(_always_true, (4, 5)) is None


def test_init_only_sets_documented_attributes():
    instance = QueryInstance(_always_true, (1, 2))
    assert instance.__dict__ == {'_test': _always_true, '_hash': (1, 2)}

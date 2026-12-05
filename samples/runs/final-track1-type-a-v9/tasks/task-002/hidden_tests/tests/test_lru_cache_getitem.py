import inspect
import pytest
from tinydb.utils import LRUCache


def test_getitem_returns_stored_value():
    cache = LRUCache(3)
    cache['alpha'] = 'value'
    assert cache['alpha'] == 'value'


def test_getitem_missing_key_raises_keyerror_with_key():
    cache = LRUCache(3)
    with pytest.raises(KeyError) as exc_info:
        cache['missing']
    assert exc_info.value.args == ('missing',)


def test_getitem_returns_zero_value():
    cache = LRUCache(3)
    cache['zero'] = 0
    assert cache['zero'] == 0


def test_getitem_returns_empty_string_value():
    cache = LRUCache(3)
    cache['empty'] = ''
    assert cache['empty'] == ''


def test_getitem_returns_false_value():
    cache = LRUCache(3)
    cache['false'] = False
    assert cache['false'] is False


def test_getitem_returns_none_value():
    cache = LRUCache(3)
    cache['none'] = None
    assert cache['none'] is None


def test_getitem_moves_accessed_key_to_end():
    cache = LRUCache(2)
    cache['a'] = 1
    cache['b'] = 2

    assert cache['a'] == 1

    cache['c'] = 3
    assert cache['a'] == 1
    assert cache['c'] == 3
    with pytest.raises(KeyError):
        cache['b']


def test_getitem_does_not_change_cache_length_on_access():
    cache = LRUCache(3)
    cache['alpha'] = 1
    cache['beta'] = 2

    assert len(cache) == 2
    assert cache['alpha'] == 1
    assert len(cache) == 2
    assert cache.capacity == 3


def test_getitem_signature_preserves_self_key_and_no_default():
    signature = inspect.signature(LRUCache.__getitem__)
    parameters = list(signature.parameters.values())

    assert [parameter.name for parameter in parameters] == ['self', 'key']
    assert parameters[1].default is inspect.Parameter.empty
    assert signature.return_annotation is not inspect.Signature.empty

import inspect

import pytest

from tinydb.storages import MemoryStorage


def test_clear_sets_memory_to_none():
    storage = MemoryStorage()
    storage.write({'key': 'value'})
    storage.clear()
    assert storage.memory is None


def test_clear_returns_none():
    storage = MemoryStorage()
    storage.write({'key': 'value'})
    assert storage.clear() is None


def test_clear_accepts_no_arguments():
    storage = MemoryStorage()
    signature = inspect.signature(storage.clear)
    assert len(signature.parameters) == 0


def test_clear_when_memory_already_none_keeps_none():
    storage = MemoryStorage()
    assert storage.memory is None
    storage.clear()
    assert storage.memory is None


def test_clear_when_memory_already_none_returns_none():
    storage = MemoryStorage()
    assert storage.clear() is None


def test_clear_after_write_resets_stored_data_to_empty():
    storage = MemoryStorage()
    storage.write({'a': 1})
    storage.clear()
    assert storage.read() is None
    assert storage.memory is None


def test_clear_preserves_read_and_write_functionality():
    storage = MemoryStorage()
    storage.write({'unchanged': True})
    assert storage.read() == {'unchanged': True}
    storage.clear()
    assert storage.read() is None
    storage.write({'after': 'clear'})
    assert storage.read() == {'after': 'clear'}


def test_memorystorage_still_exposes_existing_public_interface():
    storage = MemoryStorage()
    assert hasattr(storage, 'read')
    assert hasattr(storage, 'write')
    assert hasattr(storage, 'clear')
    assert callable(storage.read)
    assert callable(storage.write)
    assert callable(storage.clear)

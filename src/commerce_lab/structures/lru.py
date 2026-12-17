"""Fixed-capacity LRU cache implemented with a map and doubly linked list."""

from collections.abc import Hashable
from dataclasses import dataclass
from typing import Generic, TypeVar

Key = TypeVar("Key", bound=Hashable)
Value = TypeVar("Value")


@dataclass(slots=True, eq=False)
class _Entry(Generic[Key, Value]):
    key: Key
    value: Value
    previous: "_Entry[Key, Value] | None" = None
    following: "_Entry[Key, Value] | None" = None


class LRUCache(Generic[Key, Value]):
    """Expected O(1) lookup and update, with the most recent entry at the tail."""

    def __init__(self, capacity: int) -> None:
        if capacity < 0:
            raise ValueError("Cache capacity cannot be negative")
        self._capacity = capacity
        self._entries: dict[Key, _Entry[Key, Value]] = {}
        self._head: _Entry[Key, Value] | None = None
        self._tail: _Entry[Key, Value] | None = None

    def get(self, key: Key) -> Value | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        self._detach(entry)
        self._append(entry)
        return entry.value

    def put(self, key: Key, value: Value) -> None:
        if self._capacity == 0:
            return
        entry = self._entries.get(key)
        if entry is not None:
            self._detach(entry)
            entry.value = value
        else:
            entry = self._entries[key] = _Entry(key, value)
        self._append(entry)
        if len(self._entries) > self._capacity:
            assert self._head is not None
            oldest = self._head
            self._detach(oldest)
            del self._entries[oldest.key]

    def invalidate(self) -> None:
        """Clear every entry and unlink the list."""
        while self._head is not None:
            self._detach(self._head)
        self._entries.clear()

    def _detach(self, entry: _Entry[Key, Value]) -> None:
        previous, following = entry.previous, entry.following
        if previous is None:
            self._head = following
        else:
            previous.following = following
        if following is None:
            self._tail = previous
        else:
            following.previous = previous
        entry.previous = entry.following = None

    def _append(self, entry: _Entry[Key, Value]) -> None:
        entry.previous = self._tail
        if self._tail is None:
            self._head = entry
        else:
            self._tail.following = entry
        self._tail = entry

from collections import OrderedDict
from random import Random

from commerce_lab.structures.lru import LRUCache


def test_read_and_write_refresh_recency() -> None:
    cache: LRUCache[str, int] = LRUCache(2)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.get("a") == 1
    cache.put("c", 3)
    assert cache.get("b") is None
    cache.put("a", 4)
    cache.put("d", 5)
    assert cache.get("c") is None
    assert cache.get("a") == 4
    assert cache.get("d") == 5


def test_capacity_one_invalidation_and_disabled_cache() -> None:
    cache: LRUCache[int, int] = LRUCache(1)
    cache.put(1, 10)
    cache.put(2, 20)
    assert cache.get(1) is None
    assert cache.get(2) == 20
    cache.invalidate()
    assert cache.get(2) is None
    cache.put(1, 30)
    assert cache.get(1) == 30
    disabled: LRUCache[int, int] = LRUCache(0)
    disabled.put(1, 30)
    assert disabled.get(1) is None


def test_linked_list_matches_ordered_dict_under_mixed_operations() -> None:
    rng = Random(42)
    cache: LRUCache[int, int] = LRUCache(5)
    expected: OrderedDict[int, int] = OrderedDict()
    for _ in range(200):
        key, action = rng.randrange(10), rng.randrange(10)
        if action == 0:
            expected.clear()
            cache.invalidate()
        elif action < 6:
            expected[key] = action
            expected.move_to_end(key)
            if len(expected) > 5:
                expected.popitem(last=False)
            cache.put(key, action)
        else:
            assert cache.get(key) == expected.get(key)
            if key in expected:
                expected.move_to_end(key)

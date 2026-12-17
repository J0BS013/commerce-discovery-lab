"""Character trie for weighted term completion."""

from collections.abc import Iterator
from dataclasses import dataclass, field

from commerce_lab.structures.topk import ScoredItem, TopKSelector


@dataclass(slots=True)
class _Node:
    children: dict[str, "_Node"] = field(default_factory=dict)
    terminal: ScoredItem | None = None


class Trie:
    """Store a single terminal weight per normalized term and share prefixes."""

    def __init__(self) -> None:
        self._root = _Node()

    def insert(self, term: str, weight: int) -> None:
        """Insert a nonempty term or replace its weight."""
        if not term.strip() or weight < 0:
            raise ValueError(
                "Trie entries require a nonempty term and nonnegative weight"
            )
        node = self._root
        for character in term:
            child = node.children.get(character)
            if child is None:
                child = node.children[character] = _Node()
            node = child
        node.terminal = ScoredItem(term, weight)

    def suggest(self, prefix: str, limit: int) -> tuple[ScoredItem, ...]:
        """Find weighted terminals under the prefix, including the prefix itself."""
        if limit < 0:
            raise ValueError("Trie limit cannot be negative")
        if not prefix or limit == 0:
            return ()
        node = self._root
        for character in prefix:
            child = node.children.get(character)
            if child is None:
                return ()
            node = child
        return TopKSelector.select(_terminals(node), limit)


def _terminals(root: _Node) -> Iterator[ScoredItem]:
    if root.terminal is not None:
        yield root.terminal
    parents = [iter(root.children.values())]
    while parents:
        node = next(parents[-1], None)
        if node is None:
            parents.pop()
            continue
        if node.terminal is not None:
            yield node.terminal
        if node.children:
            parents.append(iter(node.children.values()))

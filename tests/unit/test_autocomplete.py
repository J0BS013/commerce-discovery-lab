import pytest

from commerce_lab.domain.tokenizer import Tokenizer
from commerce_lab.engine.autocomplete import Autocomplete, Suggestion
from commerce_lab.structures.topk import ScoredItem
from commerce_lab.structures.trie import Trie


def test_trie_term_with_children_weights_and_limits() -> None:
    trie = Trie()
    assert trie.suggest("ca", 10) == ()
    for term, weight in (("case", 2), ("cable", 5), ("cab", 2), ("car", 2)):
        trie.insert(term, weight)
    assert trie.suggest("ca", 3) == (
        ScoredItem("cable", 5),
        ScoredItem("cab", 2),
        ScoredItem("car", 2),
    )
    assert trie.suggest("cab", 10) == (ScoredItem("cable", 5), ScoredItem("cab", 2))
    trie.insert("cab", 6)
    assert trie.suggest("cab", 1) == (ScoredItem("cab", 6),)
    assert (
        trie.suggest("", 10) == trie.suggest("cab", 0) == trie.suggest("xy", 10) == ()
    )


def test_autocomplete_combines_catalog_and_training_frequencies() -> None:
    autocomplete = Autocomplete(
        [("cafe", 2), ("cable", 3)],
        ["CAFÉ", "Café travel mug", "Cafe travel mug!", ""],
        Tokenizer().normalize,
    )
    assert autocomplete.suggest("CÁ") == (
        Suggestion("cable", 3),
        Suggestion("cafe", 3),
        Suggestion("cafe travel mug", 2),
    )
    assert autocomplete.suggest(" ??") == ()
    assert autocomplete.suggest("CAFE", 1) == (Suggestion("cafe", 3),)


def test_autocomplete_default_and_maximum_limits() -> None:
    autocomplete = Autocomplete(
        ((f"model{number:02}", 1) for number in range(25)), [], Tokenizer().normalize
    )
    assert len(autocomplete.suggest("model")) == 10
    assert len(autocomplete.suggest("model", limit=20)) == 20
    with pytest.raises(ValueError, match="limit"):
        autocomplete.suggest("model", limit=21)

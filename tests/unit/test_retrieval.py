from collections.abc import Iterable
from datetime import UTC, datetime

import pytest

from commerce_lab.domain.models import Product
from commerce_lab.domain.tokenizer import Tokenizer
from commerce_lab.engine.filters import FilterSet, SearchFilters
from commerce_lab.engine.search import RetrievalResult, SearchEngine
from commerce_lab.structures.catalog import ProductCatalog
from commerce_lab.structures.inverted_index import InvertedIndex


@pytest.fixture
def products() -> tuple[Product, ...]:
    timestamp = datetime(2025, 1, 1, tzinfo=UTC)
    return (
        Product(
            "p2",
            "Café Mug",
            "Travel café mug",
            "Brand",
            "kitchen",
            (),
            1200,
            True,
            timestamp,
        ),
        Product(
            "p1",
            "Wireless Headphones",
            "Travel audio",
            "Brand",
            "electronics",
            (("model", "X100"),),
            5000,
            True,
            timestamp,
        ),
        Product(
            "p3",
            "Trail Backpack",
            "Travel pack",
            "Brand",
            "outdoors",
            (),
            3000,
            False,
            timestamp,
        ),
        Product(
            "p4",
            "Travel Bottle",
            "Insulated",
            "Brand",
            "kitchen",
            (),
            1200,
            False,
            timestamp,
        ),
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", []),
        (" .,?!", []),
        ("Wireless, HEADPHONES! X100", ["wireless", "headphones", "x100"]),
        ("Straße CAFÉ cafe\u0301", ["strasse", "cafe", "cafe"]),
        ("東京 café", ["東京", "cafe"]),
    ],
)
def test_tokenizer(text: str, expected: list[str]) -> None:
    tokenizer = Tokenizer()
    assert tokenizer.tokenize(text) == expected
    assert tokenizer.normalize(text) == " ".join(expected)
    assert tokenizer.tokenize(tokenizer.normalize(text)) == expected


def test_tokenizer_preserves_accents_when_configured() -> None:
    assert Tokenizer(strip_accents=False).tokenize("CAFÉ cafe\u0301") == [
        "café",
        "café",
    ]


def test_catalog_ids(products: tuple[Product, ...]) -> None:
    catalog = ProductCatalog(products)
    assert catalog.get("missing") is None
    assert catalog.get("p2") == products[0]
    with pytest.raises(ValueError, match="Duplicate product ID"):
        catalog.add(products[0])
    assert catalog.remove("p2") == products[0]
    assert catalog.remove("p2") is None
    catalog.add(products[0])
    assert len(catalog) == 4


def test_index_postings_and_duplicate_build(products: tuple[Product, ...]) -> None:
    index = InvertedIndex()
    assert index.candidates(["travel"]) == set()
    index.build(products)
    assert index.postings("cafe") == {"p2": 2}
    assert index.postings("missing") == {}
    assert index.candidates(["cafe", "x100", "x100"]) == {"p1", "p2"}
    with pytest.raises(ValueError, match="Duplicate product ID"):
        index.build([products[0], products[0]])
    assert index.postings("cafe") == {"p2": 2}
    index.build([])
    assert index.postings("cafe") == {}


@pytest.mark.parametrize(
    ("query", "filters", "expected"),
    [
        ("travel", SearchFilters(), ("p1", "p2", "p3", "p4")),
        ("café x100 café", SearchFilters(), ("p1", "p2")),
        (
            "travel",
            SearchFilters(
                categories=frozenset({"kitchen", "outdoors"}),
                min_price_cents=1200,
                max_price_cents=3000,
                in_stock=False,
            ),
            ("p3", "p4"),
        ),
        (
            "travel",
            SearchFilters(
                categories=frozenset({"kitchen", "outdoors"}),
                min_price_cents=1200,
                max_price_cents=1200,
                in_stock=True,
            ),
            ("p2",),
        ),
        ("travel", SearchFilters(max_price_cents=1199), ()),
        ("travel", SearchFilters(categories=frozenset({"missing"})), ()),
        ("absent", SearchFilters(), ()),
    ],
)
def test_retrieval_equivalence(
    products: tuple[Product, ...],
    query: str,
    filters: SearchFilters,
    expected: tuple[str, ...],
) -> None:
    engine = SearchEngine(products)
    result = RetrievalResult(expected, None if expected else "no_matches")
    assert engine.search(query, filters, strategy="naive") == result
    assert engine.search(query, filters, strategy="indexed") == result


def test_empty_query_empty_catalog_and_unknown_id(
    products: tuple[Product, ...],
) -> None:
    assert SearchEngine(products).search("?!") == RetrievalResult((), "empty_query")
    assert SearchEngine([]).search("wireless") == RetrievalResult((), "no_matches")
    assert (
        FilterSet(ProductCatalog(products)).apply(["missing"], SearchFilters()) == set()
    )


def test_naive_retrieval_needs_no_index(
    products: tuple[Product, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    def unexpected_build(index: InvertedIndex, products: Iterable[Product]) -> None:
        pytest.fail("Naive retrieval built an index")

    monkeypatch.setattr(InvertedIndex, "build", unexpected_build)
    assert SearchEngine(products).search(
        "headphones", strategy="naive"
    ).product_ids == ("p1",)


@pytest.mark.parametrize(("minimum", "maximum"), [(-1, None), (None, -1), (200, 100)])
def test_invalid_price_range(minimum: int | None, maximum: int | None) -> None:
    with pytest.raises(ValueError, match="[Pp]rice"):
        SearchFilters(min_price_cents=minimum, max_price_cents=maximum)

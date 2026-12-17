"""Deterministic Unicode normalization for queries and product documents."""

import unicodedata
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class Tokenizer:
    """Casefold and split on non-alphanumeric characters in O(L) expected time."""

    strip_accents: bool = True

    def tokenize(self, text: str) -> list[str]:
        """Retain Unicode letters and numbers, optionally stripping combining marks."""
        form: Literal["NFC", "NFD"] = "NFD" if self.strip_accents else "NFC"
        letters: list[str] = []
        for character in unicodedata.normalize(form, text.casefold()):
            if unicodedata.category(character).startswith("M"):
                if not self.strip_accents and letters and letters[-1] != " ":
                    letters.append(character)
            else:
                letters.append(character if character.isalnum() else " ")
        return "".join(letters).split()

    def normalize(self, text: str) -> str:
        """Return the same tokens separated by single spaces."""
        return " ".join(self.tokenize(text))


DEFAULT_TOKENIZER = Tokenizer()

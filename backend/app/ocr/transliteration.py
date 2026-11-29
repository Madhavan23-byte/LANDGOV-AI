"""
LandGov AI — Indic Script Transliteration Service.

Provides deterministic ISO 15919 / ITRANS transliteration for Indic scripts
(Tamil and Devanagari) to Romanized representations.

Architectural Rule (FR-008, Phase 0):
Transliteration operates solely as an auxiliary aid. Transliterated text is
strictly isolated from raw OCR text and is never stored as verified ground truth.
"""

import logging
from typing import Optional

logger = logging.getLogger(__name__)

# Tamil Script Mappings (ISO 15919)
TAMIL_VOWELS = {
    "\u0b85": "a",
    "\u0b86": "ā",
    "\u0b87": "i",
    "\u0b88": "ī",
    "\u0b89": "u",
    "\u0b8a": "ū",
    "\u0b8e": "e",
    "\u0b8f": "ē",
    "\u0b90": "ai",
    "\u0b92": "o",
    "\u0b93": "ō",
    "\u0b94": "au",
}

TAMIL_CONSONANTS = {
    "\u0b95": "k",
    "\u0b99": "ṅ",
    "\u0b9a": "c",
    "\u0b9e": "ñ",
    "\u0b9f": "ṭ",
    "\u0ba3": "ṇ",
    "\u0ba4": "t",
    "\u0ba8": "n",
    "\u0ba9": "ṉ",
    "\u0baa": "p",
    "\u0bae": "m",
    "\u0baf": "y",
    "\u0bb0": "r",
    "\u0bb1": "ṟ",
    "\u0bb2": "l",
    "\u0bb3": "ḷ",
    "\u0bb4": "ḻ",
    "\u0bb5": "v",
    "\u0bb6": "ś",
    "\u0bb7": "ṣ",
    "\u0bb8": "s",
    "\u0bb9": "h",
}

TAMIL_VOWEL_SIGNS = {
    "\u0bbe": "ā",
    "\u0bbf": "i",
    "\u0bc0": "ī",
    "\u0bc1": "u",
    "\u0bc2": "ū",
    "\u0bc6": "e",
    "\u0bc7": "ē",
    "\u0bc8": "ai",
    "\u0bca": "o",
    "\u0bcb": "ō",
    "\u0bcc": "au",
}

TAMIL_VIRAMA = "\u0bcd"  # Pulli
TAMIL_AYTHAM = "\u0b83"  # ஃ

# Devanagari Mappings (ISO 15919)
DEVANAGARI_VOWELS = {
    "\u0905": "a",
    "\u0906": "ā",
    "\u0907": "i",
    "\u0908": "ī",
    "\u0909": "u",
    "\u090a": "ū",
    "\u090b": "ṛ",
    "\u090f": "e",
    "\u0910": "ai",
    "\u0913": "o",
    "\u0914": "au",
}

DEVANAGARI_CONSONANTS = {
    "\u0915": "k",
    "\u0916": "kh",
    "\u0917": "g",
    "\u0918": "gh",
    "\u0919": "ṅ",
    "\u091a": "c",
    "\u091b": "ch",
    "\u091c": "j",
    "\u091d": "jh",
    "\u091e": "ñ",
    "\u091f": "ṭ",
    "\u0920": "ṭh",
    "\u0921": "ḍ",
    "\u0922": "ḍh",
    "\u0923": "ṇ",
    "\u0924": "t",
    "\u0925": "th",
    "\u0926": "d",
    "\u0927": "dh",
    "\u0928": "n",
    "\u092a": "p",
    "\u092b": "ph",
    "\u092c": "b",
    "\u092d": "bh",
    "\u092e": "m",
    "\u092f": "y",
    "\u0930": "r",
    "\u0932": "l",
    "\u0933": "ḷ",
    "\u0935": "v",
    "\u0936": "ś",
    "\u0937": "ṣ",
    "\u0938": "s",
    "\u0939": "h",
}

DEVANAGARI_VOWEL_SIGNS = {
    "\u093e": "ā",
    "\u093f": "i",
    "\u0940": "ī",
    "\u0941": "u",
    "\u0942": "ū",
    "\u0943": "ṛ",
    "\u0947": "e",
    "\u0948": "ai",
    "\u094b": "o",
    "\u094c": "au",
}

DEVANAGARI_VIRAMA = "\u094d"  # Halant
DEVANAGARI_ANUSVARA = "\u0902"
DEVANAGARI_VISARGA = "\u0903"


class IndicTransliterationService:
    """Translates Indic script text (Tamil, Devanagari) into ISO 15919 Romanized script."""

    def is_indic_text(self, text: str) -> bool:
        """Check whether string contains Indic Unicode characters (Tamil or Devanagari)."""
        for char in text:
            code = ord(char)
            # Devanagari block: U+0900 to U+097F
            # Tamil block: U+0B80 to U+0BFF
            if 0x0900 <= code <= 0x097F or 0x0B80 <= code <= 0x0BFF:
                return True
        return False

    def transliterate(self, text: str) -> Optional[str]:
        """Convert Indic script tokens to Romanized characters while leaving ASCII unchanged.

        Returns:
            Transliterated string, or None if no Indic characters were detected.
        """
        if not text or not self.is_indic_text(text):
            return None

        result: list[str] = []
        i = 0
        n = len(text)

        while i < n:
            char = text[i]

            # 1. Tamil Script Processing
            if char in TAMIL_VOWELS:
                result.append(TAMIL_VOWELS[char])
                i += 1
            elif char in TAMIL_CONSONANTS:
                base_consonant = TAMIL_CONSONANTS[char]
                # Lookahead for Virama or Vowel sign
                if i + 1 < n and text[i + 1] == TAMIL_VIRAMA:
                    result.append(base_consonant)
                    i += 2
                elif i + 1 < n and text[i + 1] in TAMIL_VOWEL_SIGNS:
                    vowel_sign = TAMIL_VOWEL_SIGNS[text[i + 1]]
                    result.append(base_consonant + vowel_sign)
                    i += 2
                else:
                    # Default inherent vowel 'a'
                    result.append(base_consonant + "a")
                    i += 1
            elif char == TAMIL_AYTHAM:
                result.append("ḵ")
                i += 1

            # 2. Devanagari Script Processing
            elif char in DEVANAGARI_VOWELS:
                result.append(DEVANAGARI_VOWELS[char])
                i += 1
            elif char in DEVANAGARI_CONSONANTS:
                base_consonant = DEVANAGARI_CONSONANTS[char]
                if i + 1 < n and text[i + 1] == DEVANAGARI_VIRAMA:
                    result.append(base_consonant)
                    i += 2
                elif i + 1 < n and text[i + 1] in DEVANAGARI_VOWEL_SIGNS:
                    vowel_sign = DEVANAGARI_VOWEL_SIGNS[text[i + 1]]
                    result.append(base_consonant + vowel_sign)
                    i += 2
                else:
                    result.append(base_consonant + "a")
                    i += 1
            elif char == DEVANAGARI_ANUSVARA:
                result.append("ṃ")
                i += 1
            elif char == DEVANAGARI_VISARGA:
                result.append("ḥ")
                i += 1

            # 3. Standard ASCII / Punctuation / Digits
            else:
                result.append(char)
                i += 1

        return "".join(result)

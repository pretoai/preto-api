"""Custom Presidio recognizers for Indian PII entity types.

Supports DPDP Act compliance for the Indian market. Each recognizer implements
a validate() method where possible to reduce false positives.
"""

import re

from presidio_analyzer import Pattern, PatternRecognizer


class INPANRecognizer(PatternRecognizer):
    """Permanent Account Number (PAN) — 10-char alphanumeric issued by Income Tax Dept."""

    PATTERNS = [
        Pattern(
            name="PAN",
            regex=r"\b[A-Z]{5}[0-9]{4}[A-Z]\b",
            score=0.85,
        )
    ]
    CONTEXT = ["pan", "permanent account", "income tax"]

    def __init__(self) -> None:
        super().__init__(
            supported_entity="IN_PAN",
            patterns=self.PATTERNS,
            context=self.CONTEXT,
        )


class INAadhaarRecognizer(PatternRecognizer):
    """Aadhaar — 12-digit unique identity number issued by UIDAI.

    Uses Verhoeff checksum validation to reduce false positives. Spaces/hyphens
    between groups are tolerated (e.g. "1234 5678 9012").
    """

    PATTERNS = [
        Pattern(
            name="AADHAAR_SPACED",
            regex=r"\b[2-9][0-9]{3}[\s\-]?[0-9]{4}[\s\-]?[0-9]{4}\b",
            score=0.75,
        )
    ]
    CONTEXT = ["aadhaar", "aadhar", "uid", "uidai"]

    # Verhoeff multiplication table
    _D = [
        [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
        [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
        [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
        [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
        [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
        [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
        [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
        [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
        [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
        [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
    ]
    _P = [
        [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
        [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
        [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
        [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
        [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
        [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
        [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
        [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
    ]

    def __init__(self) -> None:
        super().__init__(
            supported_entity="IN_AADHAAR",
            patterns=self.PATTERNS,
            context=self.CONTEXT,
        )

    @classmethod
    def _verhoeff_validate(cls, num: str) -> bool:
        digits = [int(d) for d in reversed(num)]
        c = 0
        for i, d in enumerate(digits):
            c = cls._D[c][cls._P[i % 8][d]]
        return c == 0

    def validate_result(self, pattern_text: str) -> bool:
        digits = re.sub(r"[\s\-]", "", pattern_text)
        if len(digits) != 12 or not digits.isdigit():
            return False
        return self._verhoeff_validate(digits)


class INIFSCRecognizer(PatternRecognizer):
    """IFSC — 11-char bank branch code (first 4 chars = bank code, 5th = 0, last 6 = branch)."""

    PATTERNS = [
        Pattern(
            name="IFSC",
            regex=r"\b[A-Z]{4}0[A-Z0-9]{6}\b",
            score=0.80,
        )
    ]
    CONTEXT = ["ifsc", "branch code", "neft", "rtgs", "imps", "bank"]

    def __init__(self) -> None:
        super().__init__(
            supported_entity="IN_IFSC",
            patterns=self.PATTERNS,
            context=self.CONTEXT,
        )


class INMobileRecognizer(PatternRecognizer):
    """Indian mobile number — 10 digits starting with 6-9, with optional +91 prefix."""

    PATTERNS = [
        Pattern(
            name="MOBILE_WITH_CODE",
            regex=r"(?:\+91[\s\-]?)?[6-9][0-9]{9}\b",
            score=0.65,
        )
    ]
    CONTEXT = ["mobile", "phone", "contact", "whatsapp", "call"]

    def __init__(self) -> None:
        super().__init__(
            supported_entity="IN_MOBILE",
            patterns=self.PATTERNS,
            context=self.CONTEXT,
        )


class INVoterIDRecognizer(PatternRecognizer):
    """Voter ID (EPIC) — 3 letters + 7 digits issued by Election Commission of India."""

    PATTERNS = [
        Pattern(
            name="VOTER_ID",
            regex=r"\b[A-Z]{3}[0-9]{7}\b",
            score=0.75,
        )
    ]
    CONTEXT = ["voter", "election", "epic", "voter id", "voter card"]

    def __init__(self) -> None:
        super().__init__(
            supported_entity="IN_VOTER_ID",
            patterns=self.PATTERNS,
            context=self.CONTEXT,
        )


class INPassportRecognizer(PatternRecognizer):
    """Indian passport number — 1 letter + 7 digits."""

    PATTERNS = [
        Pattern(
            name="PASSPORT",
            regex=r"\b[A-PR-WY][1-9][0-9]{6}[1-9]\b",
            score=0.80,
        )
    ]
    CONTEXT = ["passport", "travel document"]

    def __init__(self) -> None:
        super().__init__(
            supported_entity="IN_PASSPORT",
            patterns=self.PATTERNS,
            context=self.CONTEXT,
        )


class INUPIRecognizer(PatternRecognizer):
    """UPI ID — username@provider format used for digital payments."""

    PATTERNS = [
        Pattern(
            name="UPI",
            regex=r"\b[a-zA-Z0-9.\-_]{3,}@[a-zA-Z]{3,}\b",
            score=0.70,
        )
    ]
    CONTEXT = ["upi", "gpay", "phonepe", "paytm", "bhim", "payment"]

    def __init__(self) -> None:
        super().__init__(
            supported_entity="IN_UPI",
            patterns=self.PATTERNS,
            context=self.CONTEXT,
        )


class INBankAccountRecognizer(PatternRecognizer):
    """Indian bank account number — 9 to 18 digits."""

    PATTERNS = [
        Pattern(
            name="BANK_ACCOUNT",
            regex=r"\b[0-9]{9,18}\b",
            score=0.55,  # Lower score; requires context words to boost
        )
    ]
    CONTEXT = ["account number", "account no", "bank account", "savings account", "current account"]

    def __init__(self) -> None:
        super().__init__(
            supported_entity="IN_BANK_ACCOUNT",
            patterns=self.PATTERNS,
            context=self.CONTEXT,
        )


# All Indian recognizers in registration order
ALL_INDIAN_RECOGNIZERS = [
    INPANRecognizer,
    INAadhaarRecognizer,
    INIFSCRecognizer,
    INMobileRecognizer,
    INVoterIDRecognizer,
    INPassportRecognizer,
    INUPIRecognizer,
    INBankAccountRecognizer,
]

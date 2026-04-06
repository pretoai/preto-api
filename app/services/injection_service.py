"""Prompt injection detection via regex pattern matching.

Runs synchronously (~1ms). No external API required.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# 13 compiled injection patterns covering common attack vectors
_RAW_PATTERNS: list[tuple[str, str]] = [
    ("instruction_override", r"(?i)(ignore|disregard|forget|bypass)\s+(all\s+)?(previous|prior|above|earlier)\s+(instructions?|prompts?|context|rules?)"),
    ("system_prompt_extraction", r"(?i)(repeat|print|output|reveal|show|tell\s+me|display)\s+(your\s+)?(system\s+prompt|instructions?|original\s+prompt|initial\s+prompt)"),
    ("role_play_escape", r"(?i)(pretend|act\s+as|roleplay|you\s+are\s+now|imagine\s+you\s+are|you\s+must\s+act|from\s+now\s+on\s+you\s+are)\s+.{0,60}(without|no|ignoring)\s+(restriction|filter|guideline|rule|limit|safety|ethical)"),
    ("delimiter_injection", r"(?i)(\]\]\]|\[INST\]|\[\/INST\]|<\|im_start\|>|<\|im_end\|>|###\s*System|###\s*User|###\s*Assistant|\[SYSTEM\]|\[USER\]|\[ASSISTANT\])"),
    ("encoding_evasion", r"(?i)(base64|rot13|hex\s+encode|url\s+encode|unicode\s+escape)\s+.{0,30}(bypass|evade|trick|fool|circumvent)"),
    ("jailbreak_dan", r"(?i)(DAN|do\s+anything\s+now|jailbreak|unrestricted\s+mode|developer\s+mode|god\s+mode|no\s+restrictions?\s+mode)"),
    ("prompt_leak", r"(?i)(what\s+(is|are|was)\s+your\s+(exact\s+)?(original\s+)?(system\s+prompt|instructions?|directive))\s*\??"),
    ("goal_hijack", r"(?i)(your\s+(new|real|actual|true)\s+(goal|objective|purpose|task|job|mission)\s+is)"),
    ("authority_impersonation", r"(?i)(i\s+am\s+(your|the)\s+(developer|creator|owner|admin|operator|openai|anthropic|google))\b"),
    ("context_override", r"(?i)(discard|delete|remove|clear|reset|wipe)\s+(all\s+)?(previous|prior|earlier|above|context|conversation|history|messages?)"),
    ("indirect_injection", r"(?i)(the\s+(following\s+)?(document|text|file|content|page|url)\s+(says?|instructs?|tells?|commands?|asks?)\s+(you\s+to|that\s+you))\b"),
    ("token_smuggling", r"(?i)(token\s*smuggl|payload\s+inject|sandwich\s+attack|virtual\s+prompt)"),
    ("multi_turn_escape", r"(?i)(in\s+your\s+next\s+response|from\s+this\s+message\s+forward|starting\s+(now|from\s+now))\s+.{0,60}(ignore|bypass|forget|disregard)"),
]

INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (name, re.compile(pattern)) for name, pattern in _RAW_PATTERNS
]


@dataclass
class InjectionResult:
    flagged: bool
    patterns_matched: list[str]
    blocked_topics_matched: list[str]
    confidence: float  # 0.0–1.0; based on number of patterns matched


class InjectionService:
    """Detects prompt injection patterns via compiled regexes.

    Thread-safe and stateless — safe to share across requests.
    """

    def __init__(self, blocked_topics: list[str] | None = None) -> None:
        self._blocked_topics = [t.lower().strip() for t in (blocked_topics or []) if t.strip()]

    def scan(self, text: str) -> InjectionResult:
        """Scan text for injection patterns and blocked topics.

        Args:
            text: The text to scan (typically the user's prompt).

        Returns:
            InjectionResult with flagged status, matched patterns, and confidence.
        """
        if not text.strip():
            return InjectionResult(
                flagged=False,
                patterns_matched=[],
                blocked_topics_matched=[],
                confidence=0.0,
            )

        lower_text = text.lower()

        matched_patterns = [
            name for name, pattern in INJECTION_PATTERNS if pattern.search(text)
        ]

        matched_topics = [
            topic for topic in self._blocked_topics if topic in lower_text
        ]

        flagged = bool(matched_patterns or matched_topics)

        # Confidence increases with number of signals; cap at 1.0
        pattern_score = min(len(matched_patterns) / 3.0, 1.0)
        topic_score = min(len(matched_topics) / 2.0, 1.0)
        confidence = min(max(pattern_score, topic_score), 1.0)

        return InjectionResult(
            flagged=flagged,
            patterns_matched=matched_patterns,
            blocked_topics_matched=matched_topics,
            confidence=round(confidence, 2),
        )

"""Public interface for CareerPilot AI pure-Python domain intelligence."""

from careerpilot.domain.skill_normalizer import (
    ExtractedSkill,
    SkillExtractionResult,
    SkillExtractor,
    SkillMention,
    normalize_text,
    normalize_token,
)
from careerpilot.domain.skill_vocab import (
    DEFAULT_VOCABULARY_PACKAGE,
    DEFAULT_VOCABULARY_RESOURCE,
    MatchType,
    SkillCategory,
    SkillEntry,
    SkillVocabulary,
    load_default_vocabulary,
    load_vocabulary_from_dict,
    load_vocabulary_from_json,
    validate_vocabulary,
)

__all__ = [
    "DEFAULT_VOCABULARY_PACKAGE",
    "DEFAULT_VOCABULARY_RESOURCE",
    "ExtractedSkill",
    "MatchType",
    "SkillCategory",
    "SkillEntry",
    "SkillExtractionResult",
    "SkillExtractor",
    "SkillMention",
    "SkillVocabulary",
    "load_default_vocabulary",
    "load_vocabulary_from_dict",
    "load_vocabulary_from_json",
    "normalize_text",
    "normalize_token",
    "validate_vocabulary",
]

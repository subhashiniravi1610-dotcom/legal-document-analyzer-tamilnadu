"""
Translation Provider Factory.
Provides instantiation and fallback handling for LLM and Domain translation providers.
"""

from typing import Optional
import app.config as config
from app.services.translation.base_provider import BaseTranslationProvider, TranslationResult
from app.services.translation.openai_provider import OpenAITranslationProvider
from app.services.translation.domain_fallback_provider import DomainFallbackTranslationProvider


class HybridTranslationProvider(BaseTranslationProvider):
    """
    Hybrid provider that attempts OpenAI-compatible LLM translation if configured,
    and automatically falls back to DomainFallbackTranslationProvider on network
    or API key errors with zero user interruption.
    """

    def __init__(self, preferred_provider: Optional[str] = None):
        self.preferred_provider = (preferred_provider or config.TRANSLATION_PROVIDER).lower()
        self.domain_provider = DomainFallbackTranslationProvider()
        self.openai_provider: Optional[OpenAITranslationProvider] = None

        if config.is_openai_configured():
            try:
                self.openai_provider = OpenAITranslationProvider()
            except Exception as e:
                config.logger.warning(f"Could not initialize OpenAI provider: {config.sanitize_sensitive_text(str(e))}")

    def translate(
        self,
        text: str,
        source_lang: str,
        document_category: str,
        is_reviewed: bool = False,
        confidence_score: float = 100.0,
        page_num: int = 1,
    ) -> TranslationResult:
        # Check if pure English
        if source_lang == "English" or not any(0x0B80 <= ord(c) <= 0x0BFF for c in (text or "")):
            return self.domain_provider.translate(
                text=text,
                source_lang="English",
                document_category=document_category,
                is_reviewed=is_reviewed,
                confidence_score=confidence_score,
                page_num=page_num,
            )

        # Attempt OpenAI if configured and preferred
        if self.openai_provider and "openai" in self.preferred_provider:
            try:
                result = self.openai_provider.translate(
                    text=text,
                    source_lang=source_lang,
                    document_category=document_category,
                    is_reviewed=is_reviewed,
                    confidence_score=confidence_score,
                    page_num=page_num,
                )
                if result.translation_status != "FAILED":
                    return result
                config.logger.warning(f"OpenAI translation failed ({result.error_message}); falling back to Domain Engine.")
            except Exception as err:
                config.logger.warning(f"Error invoking OpenAI provider: {config.sanitize_sensitive_text(str(err))}; falling back to Domain Engine.")

        # Fallback to Domain Specialized Engine
        return self.domain_provider.translate(
            text=text,
            source_lang=source_lang,
            document_category=document_category,
            is_reviewed=is_reviewed,
            confidence_score=confidence_score,
            page_num=page_num,
        )

    def translate_structured_blocks(
        self,
        blocks: list[dict],
        document_category: str = "Encumbrance Certificate (EC)",
        page_num: int = 1,
    ) -> dict[str, str]:
        """Translate structured cells/blocks using OpenAI when available, with Domain fallback."""
        if self.openai_provider and "openai" in self.preferred_provider:
            oai_map = self.openai_provider.translate_structured_blocks(
                blocks=blocks,
                document_category=document_category,
                page_num=page_num,
            )
            if oai_map:
                # Ensure every requested block ID is populated; fill any missing id via domain fallback
                fallback_needed = [b for b in blocks if str(b.get("id", "")) not in oai_map]
                if fallback_needed:
                    fb_map = self.domain_provider.translate_structured_blocks(
                        fallback_needed, document_category=document_category, page_num=page_num
                    )
                    oai_map.update(fb_map)
                return oai_map
        return self.domain_provider.translate_structured_blocks(
            blocks=blocks,
            document_category=document_category,
            page_num=page_num,
        )


def get_translation_provider(provider_type: Optional[str] = None) -> BaseTranslationProvider:
    """
    Factory function returning the appropriate translation provider instance.
    """
    ptype = (provider_type or config.TRANSLATION_PROVIDER).lower()
    if ptype == "domain" or ptype == "local":
        return DomainFallbackTranslationProvider()
    elif ptype == "openai" and config.is_openai_configured():
        return HybridTranslationProvider(preferred_provider="openai")
    else:
        return HybridTranslationProvider(preferred_provider="domain")

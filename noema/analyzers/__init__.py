"""Analizzatori integrati. Plugin esterni: vedi docs/PLUGINS.md."""
from .base import REGISTRY, Analysis, Analyzer, Asset, Context, Registry, guess_mime
from .document import DocxAnalyzer, OfficeAnalyzer, PdfAnalyzer
from .image import ImageAnalyzer
from .media import AudioAnalyzer, VideoAnalyzer
from .text import TextAnalyzer

for _a in (TextAnalyzer(), PdfAnalyzer(), DocxAnalyzer(), OfficeAnalyzer(), ImageAnalyzer(), AudioAnalyzer(),
           VideoAnalyzer()):
    REGISTRY.register(_a)

__all__ = ["REGISTRY", "Analysis", "Analyzer", "Asset", "Context", "Registry", "guess_mime"]

"""NOEMA — archiviazione semantica universale.

API principale:
    noema.pack(path, out=None, level=2, enrichment=None)  -> crea un archivio .nma
    noema.open(path)                                       -> NoemaArchive
    noema.Library(folder)                                  -> ricerca su più archivi
"""
__version__ = "1.0.0"

from .builder import pack, prepare  # noqa: E402
from .engine import Library, NoemaArchive  # noqa: E402
from .engine.reader import open_archive as open  # noqa: E402,A001
from .levels import LEVELS, LOSS_MATRIX  # noqa: E402

__all__ = ["pack", "prepare", "open", "NoemaArchive", "Library", "LEVELS", "LOSS_MATRIX", "__version__"]

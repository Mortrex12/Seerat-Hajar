"""Arabic text normalization for training targets and WER scoring.

WER on Arabic is inflated by spelling variants that are not recognition errors (أ/إ/ا,
ة/ه, ى/ي, diacritics, tatweel, punctuation). We score on normalized text so the number
reflects what the model actually heard. Dialect spellings (e.g. چ / تش for the Hasawi
affricated kaf) are kept: they are exactly what we want the model to learn.
"""
import re

_DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_INDIC = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def normalize(text: str) -> str:
    t = _DIACRITICS.sub("", text).translate(_INDIC)
    t = re.sub("[إأآٱ]", "ا", t)
    t = t.replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()

import hashlib
from pathlib import Path
from functools import lru_cache
import os

from .config import ENCODING, ROOT

os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(ROOT / ".cache" / "tokenizer"))

# Cache filenames and integrity digests match tiktoken 0.14's OpenAI vocabularies.
VOCABULARIES = {
    "cl100k_base": "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7",
    "o200k_base": "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d",
    "p50k_base": "94b5ca7dff4d00767bc256fdd1b27e5b17361d7b8a5f968547f9f23eb70d2069",
    "r50k_base": "306cd27f03c1a714eca7108e03d66b7dc042abe8c258b44c199a7ed9838dd930",
}

@lru_cache(maxsize=4)
def encoder():
    try:
        import tiktoken
        variant = {"p50k_edit": "p50k_base", "o200k_harmony": "o200k_base"}.get(ENCODING, ENCODING)
        expected = VOCABULARIES.get(variant)
        if expected is None or not os.environ["TIKTOKEN_CACHE_DIR"]:
            return None
        url = f"https://openaipublic.blob.core.windows.net/encodings/{variant}.tiktoken"
        path = Path(os.environ["TIKTOKEN_CACHE_DIR"]) / hashlib.sha1(url.encode()).hexdigest()
        with path.open("rb") as vocabulary:
            if hashlib.file_digest(vocabulary, "sha256").hexdigest() != expected:
                return None
        return tiktoken.get_encoding(ENCODING)
    except (ImportError, OSError, ValueError):
        return None


def tokenizer_name() -> str:
    return ENCODING if encoder() else "UTF-8 byte bound (conservative estimate)"


def count(text: str) -> int:
    model = encoder()
    return len(model.encode_ordinary(text)) if model else len(text.encode("utf-8"))


def prefix(text: str, budget: int) -> str:
    if count(text) <= budget:
        return text
    if budget <= 0:
        return ""
    model = encoder()
    if not model:
        return text.encode("utf-8")[:budget].decode("utf-8", errors="ignore")
    result = model.decode_bytes(model.encode_ordinary(text)[:budget]).decode("utf-8", errors="ignore")
    while result and count(result) > budget:
        result = result[:-1]
    return result

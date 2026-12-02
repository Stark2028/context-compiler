"""Populate tiktoken's local, hash-verified vocabulary cache."""
from pathlib import Path
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.config import ENCODING, ROOT

import tiktoken

os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(ROOT / ".cache" / "tokenizer"))
model = tiktoken.get_encoding(ENCODING)
print(f"Ready: {model.name}")

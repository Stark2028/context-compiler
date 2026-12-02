import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
if os.getenv("CC_CONVERSION_WORKER") != "1":
    load_dotenv(ROOT / ".env")
DATA = Path(os.getenv("CC_DATA_DIR", str(ROOT / ".data"))).resolve()
MAX_UPLOAD = 10 * 1024 * 1024
MAX_TEXT = 750_000
MAX_DOCUMENT_CHUNKS = 2048
MAX_CORPUS_CHUNKS = 4096
MAX_CORPUS_CHARS = 2_250_000
MAX_LIBRARY_DOCUMENTS = 100
MAX_STORED_DOCUMENTS = 1000
CONVERT_TIMEOUT = 25
PRICE = float(os.getenv("CC_INPUT_PRICE", "1.00"))
ENCODING = os.getenv("CC_TOKENIZER", "cl100k_base")
ORIGINS = tuple(value.strip() for value in os.getenv(
    "CC_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
).split(",") if value.strip())
COOKIE_SECURE = os.getenv("CC_COOKIE_SECURE") == "1"
MCP_OWNER = "mcp-local"

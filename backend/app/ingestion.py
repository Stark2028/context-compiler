import csv
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

from .config import CONVERT_TIMEOUT, MAX_TEXT, MAX_UPLOAD, ROOT

SOURCE = {".py", ".js", ".jsx", ".ts", ".tsx", ".sql", ".rs", ".go", ".java", ".cs", ".cpp", ".c", ".css", ".rb"}
OFFICE = {".docx": "word/document.xml", ".xlsx": "xl/workbook.xml", ".pptx": "ppt/presentation.xml"}
SUPPORTED = SOURCE | OFFICE.keys() | {".pdf", ".txt", ".md", ".markdown", ".csv", ".html", ".htm", ".json"}
SENSITIVE = re.compile(r"(^[.]|(^|[._ -])(secrets?|credentials?|passwords?|id_rsa|id_ed25519|api[._ -]?keys?|private[._ -]?keys?|config|settings)([._ -]|$))", re.I)


class IngestError(ValueError):
    pass


def clean_name(name: str) -> str:
    name = re.split(r"[/\\]", name)[-1].strip()
    if not name or len(name) > 180 or any(ord(ch) < 32 for ch in name) or SENSITIVE.search(name):
        raise IngestError("Use a supported file with a non-sensitive filename.")
    return name


def signature(name: str, data: bytes) -> tuple[str, str]:
    suffix = Path(clean_name(name)).suffix.lower()
    if suffix not in SUPPORTED:
        raise IngestError(f"Unsupported file extension: {suffix or '(none)'}.")
    if not data or len(data) > MAX_UPLOAD:
        raise IngestError("File must be nonempty and no larger than 10 MiB.")
    if suffix == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise IngestError("The file does not have a PDF signature.")
    elif suffix in OFFICE:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                entries = archive.infolist()
                if len(entries) > 4096 or sum(e.file_size for e in entries) > 48 * 1024 * 1024:
                    raise IngestError("Expanded Office archive exceeds resource limits.")
                if any(e.flag_bits & 1 for e in entries):
                    raise IngestError("Encrypted Office archives are unsupported.")
                if OFFICE[suffix] not in archive.namelist() or "[Content_Types].xml" not in archive.namelist():
                    raise IngestError("Office file contents do not match its extension.")
        except zipfile.BadZipFile as exc:
            raise IngestError("Invalid Office archive.") from exc
    else:
        plaintext(data)
    return suffix, hashlib.sha256(data).hexdigest()


def plaintext(data: bytes) -> str:
    try:
        text = data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
    except UnicodeError as exc:
        raise IngestError("Expected UTF-8 or BOM-marked UTF-16 text.") from exc
    if any(ord(c) < 32 and c not in "\t\r\n\f" for c in text):
        raise IngestError("Binary data cannot be read as plain text.")
    if len(text) > MAX_TEXT:
        raise IngestError("Source text exceeds the conversion limit.")
    return text


def markdown_table(rows: list[list[str]]) -> str:
    width = max(map(len, rows))
    if (len(rows) + 1) * width * 3 > MAX_TEXT:
        raise IngestError("Expanded CSV table exceeds the conversion limit.")
    def line(row):
        cells = [cell.replace("|", r"\|").replace("\n", "<br>") for cell in row]
        return "| " + " | ".join(cells + [""] * (width - len(row))) + " |"
    return "\n".join([line(rows[0]), line(["---"] * width), *(line(row) for row in rows[1:])])


def convert_worker(suffix: str, data: bytes) -> str:
    if suffix == ".pdf":
        from pypdf import PdfReader

        pdf = PdfReader(io.BytesIO(data))
        if pdf.is_encrypted or len(pdf.pages) > 350:
            raise IngestError("PDF must be unencrypted and have at most 350 pages.")
        pages = []
        size = 0
        for number, page in enumerate(pdf.pages, 1):
            body = (page.extract_text() or "").strip()
            if body:
                size += len(body)
                if size > MAX_TEXT:
                    raise IngestError("Extracted text exceeds the conversion limit.")
                pages.append(f"## PDF page {number}\n\n{body}")
        if not pages:
            raise IngestError("No extractable PDF text. Run OCR on the scanned file and upload it again.")
        return "\n\n".join(pages)
    if suffix in OFFICE or suffix in {".html", ".htm"}:
        from markitdown import MarkItDown, StreamInfo
        if suffix in {".html", ".htm"} and not re.search(r"<(?:!doctype\s+html|html|body|article|section|main|div|p|h[1-6]|table)\b", plaintext(data), re.I):
            raise IngestError("Expected an HTML document or fragment.")
        return MarkItDown(enable_plugins=False).convert_stream(
            io.BytesIO(data), stream_info=StreamInfo(extension=suffix)
        ).markdown
    text = plaintext(data)
    if suffix == ".csv":
        if len(text) > MAX_TEXT:
            raise IngestError("CSV exceeds the conversion limit.")
        rows = list(csv.reader(io.StringIO(text), strict=True))
        if not rows or not any(map(len, rows)):
            raise IngestError("CSV has no cells.")
        if len(rows) > 20_000 or max(map(len, rows)) > 128:
            raise IngestError("CSV exceeds the row or column limit.")
        return markdown_table(rows)
    if suffix == ".json":
        text = json.dumps(json.loads(text), ensure_ascii=False, indent=2, allow_nan=False)
    if suffix in SOURCE or suffix == ".json":
        longest = max((len(run) for run in re.findall(r"\x60+", text)), default=2)
        fence = chr(96) * max(3, longest + 1)
        text = f"{fence}{suffix[1:]}\n{text.rstrip()}\n{fence}"
    return text


def convert(suffix: str, data: bytes) -> str:
    environment = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR",
                    "PATH", "LANG", "LC_ALL", "USERPROFILE", "HOME") if key in os.environ}
    environment.update(CC_CONVERSION_WORKER="1", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "backend.app.ingestion", suffix], input=data,
            capture_output=True, timeout=CONVERT_TIMEOUT, cwd=ROOT, check=False, env=environment,
        )
    except subprocess.TimeoutExpired as exc:
        raise IngestError("Document conversion timed out.") from exc
    if proc.returncode:
        detail = proc.stdout.decode("utf-8", errors="replace").strip()
        raise IngestError(detail[:240] or "Document is corrupt or could not be converted.")
    text = proc.stdout.decode("utf-8").strip()
    if not text:
        raise IngestError("No readable text was converted.")
    if len(text) > MAX_TEXT:
        raise IngestError("Extracted text exceeds the conversion limit.")
    return text


if __name__ == "__main__":
    try:
        converted = convert_worker(sys.argv[1], sys.stdin.buffer.read(MAX_UPLOAD + 1))
        if len(converted) > MAX_TEXT:
            raise IngestError("Extracted text exceeds the conversion limit.")
        sys.stdout.buffer.write(converted.encode("utf-8"))
    except IngestError as exc:
        sys.stdout.buffer.write(str(exc).encode("utf-8"))
        sys.exit(2)
    except Exception:
        sys.exit(2)

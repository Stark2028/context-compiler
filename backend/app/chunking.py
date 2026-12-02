import hashlib
import re
from collections.abc import Iterator

from .config import MAX_DOCUMENT_CHUNKS
from .limits import CorpusLimitError
from .models import Chunk, IngestOptions
from .tokens import count, prefix

HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(\x60{3,}|~{3,})(.*)$")


def sections(lines: list[str]) -> Iterator[tuple[str, int, int, list[str]]]:
    path: list[tuple[int, str]] = []
    start = 0
    fence = ""
    for index, line in enumerate(lines):
        marker = FENCE.match(line)
        if marker:
            mark, language = marker.groups()
            if not fence:
                fence = mark
            elif mark.startswith(fence) and not language.strip():
                fence = ""
            continue
        match = HEADING.match(line) if not fence else None
        if not match:
            continue
        depth = len(match[1])
        if any(item.strip() for item in lines[start:index]):
            yield " / ".join(label for _, label in path) or "Overview", start + 1, index, lines[start:index]
        elif path and path[-1][0] >= depth:
            yield " / ".join(label for _, label in path), start, start, [path[-1][1]]
        path = [(level, label) for level, label in path if level < depth]
        path.append((depth, match[2].strip()[:160]))
        start = index + 1
    if any(item.strip() for item in lines[start:]):
        yield " / ".join(label for _, label in path) or "Overview", start + 1, len(lines), lines[start:]
    elif path:
        yield " / ".join(label for _, label in path), start, start, [path[-1][1]]


def blocks(lines: list[str]) -> Iterator[tuple[int, list[str]]]:
    index = 0
    while index < len(lines):
        if not lines[index].strip():
            index += 1
            continue
        start = index
        marker = FENCE.match(lines[index])
        table = lines[index].lstrip().startswith("|")
        index += 1
        while index < len(lines):
            line = lines[index]
            if marker:
                close = FENCE.match(line)
                index += 1
                if close and close[1].startswith(marker[1]) and not close[2].strip():
                    break
            elif table and line.lstrip().startswith("|"):
                index += 1
            elif not table and line.strip() and not line.lstrip().startswith("|") and not FENCE.match(line):
                index += 1
            else:
                break
        yield start, lines[start:index]


def pieces(lines: list[str], limit: int, overlap: int) -> Iterator[tuple[str, int, int]]:
    for offset, block in blocks(lines):
        text = "\n".join(block)
        if len(text) <= limit * 8 and count(text) <= limit:
            yield text, offset, offset + len(block) - 1
            continue
        marker = FENCE.match(block[0])
        header = ""
        footer = ""
        head_lines = 0
        if marker:
            header, footer, head_lines = block[0] + "\n", "\n" + marker[1], 1
            end = -1 if len(block) > 1 and block[-1].strip() == marker[1] else len(block)
            text = "\n".join(block[1:end])
        elif len(block) >= 3 and block[0].lstrip().startswith("|") and count("\n".join(block[:2])) < limit // 2:
            header, head_lines = "\n".join(block[:2]) + "\n", 2
            text = "\n".join(block[2:])
        if count(header + footer) > limit // 2:
            header, footer, head_lines = "", "", 0
            text = "\n".join(block)
        carry = ""
        line = offset + head_lines
        cursor = 0
        while cursor < len(text):
            available = limit - count(header + footer + carry) - 2
            # Bound each tokenizer invocation, including inputs with no line or word boundary.
            fragment = text[cursor:cursor + max(1024, available * 8)]
            part = prefix(fragment, available)
            if cursor + len(part) < len(text):
                boundary = part.rfind("\n")
                if boundary < 0 or not header:
                    boundary = max(boundary, part.rfind(" "))
                if boundary > (0 if header else len(part) * 0.55):
                    part = part[:boundary + 1]
            piece = header + carry + part.rstrip() + footer
            while part and count(piece) > limit:
                part = part[:-1]
                piece = header + carry + part.rstrip() + footer
            if not part:
                raise CorpusLimitError("Chunk size and overlap could not accommodate a source fragment.")
            end_line = line + part.rstrip("\n").count("\n")
            if piece.strip():
                yield piece, max(offset, line - carry.count("\n")), end_line
            line += part.count("\n")
            cursor += len(part)
            carry = ""
            if not header and overlap:
                carry = part[-min(overlap * 2, len(part)):].lstrip()
                while count(carry) > overlap:
                    carry = carry[1:]
                carry += " " if carry else ""


def chunk_document(document_id: str, markdown: str, options: IngestOptions) -> list[Chunk]:
    result: list[Chunk] = []
    for section_index, (heading, line, _, body) in enumerate(sections(markdown.splitlines())):
        pending = ""
        begin = end = 0

        def emit(content: str, first: int, last: int) -> None:
            ordinal = len(result)
            if ordinal >= MAX_DOCUMENT_CHUNKS:
                raise CorpusLimitError("Document contains too many sections. Use larger chunks or split the document.")
            key = hashlib.sha256(f"{document_id}:{ordinal}:{heading}:{content}".encode()).hexdigest()[:24]
            page = re.search(r"(?:^| / )PDF page (\d+)", heading)
            location = {"line_start": line + first, "line_end": line + last}
            if page:
                location["page"] = int(page[1])
            result.append(Chunk(chunk_id=f"ch_{key}", document_id=document_id, heading=heading,
                                content=content, token_count=count(content), section_index=section_index,
                                source_location=location, metadata={"ordinal": ordinal}))

        for item, first, last in pieces(body, options.size, options.overlap):
            joined = f"{pending}\n\n{item}" if pending else item
            if pending and count(joined) > options.size:
                emit(pending, begin, end)
                pending = ""
            if not pending:
                begin = first
            pending = f"{pending}\n\n{item}" if pending else item
            end = last
        if pending:
            emit(pending, begin, end)
    return result

"""Trusted local MCP process. Instances share the mcp-local document library."""
import os
import stat
from contextlib import ExitStack
from pathlib import Path
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from .config import DATA, MAX_UPLOAD, MCP_OWNER
from .ingestion import SENSITIVE, SUPPORTED, IngestError
from .models import ChunkId, CompileRequest, DocumentId, Ids, IngestOptions, Mode, Query, SearchRequest
from .service import compile_context as compile_document_context
from .service import ingest, search_context as search_documents
from .storage import Store


def allowed_file(root: Path, relative: str) -> Path:
    path = Path(relative)
    if (path.is_absolute() or path.drive or path.root or not path.parts
            or any(part in {".", ".."} or ":" in part or SENSITIVE.search(part) for part in path.parts)):
        raise IngestError("Use a non-sensitive relative path inside the import directory.")
    try:
        root = root.resolve(strict=True)
        cursor = root
        for part in path.parts:
            cursor /= part
            if cursor.is_symlink() or cursor.is_junction():
                raise IngestError("Linked files and directories cannot be imported.")
        resolved = cursor.resolve(strict=True)
        if not resolved.is_relative_to(root) or not resolved.is_file():
            raise IngestError("File is outside the import directory or is not a regular file.")
        if resolved.suffix.lower() not in SUPPORTED:
            raise IngestError("Unsupported import type.")
        return resolved
    except (OSError, RuntimeError) as exc:
        raise IngestError("File could not be opened inside the import directory.") from exc


def read_import(root: Path, relative: str) -> tuple[str, bytes]:
    source = allowed_file(root, relative)
    try:
        if os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"):
            with ExitStack() as handles:
                directory = os.open(root.resolve(strict=True), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                handles.callback(os.close, directory)
                parts = Path(relative).parts
                for component in parts[:-1]:
                    directory = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                    handles.callback(os.close, directory)
                fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
                with os.fdopen(fd, "rb") as stream:
                    if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                        raise IngestError("The import must be a regular file.")
                    return source.name, stream.read(MAX_UPLOAD + 1)
        expected = source.stat(follow_symlinks=False)
        with source.open("rb") as stream:
            opened = os.fstat(stream.fileno())
            if ((expected.st_dev, expected.st_ino) != (opened.st_dev, opened.st_ino)
                    or not stat.S_ISREG(opened.st_mode) or allowed_file(root, relative) != source):
                raise IngestError("The import changed while it was being opened.")
            return source.name, stream.read(MAX_UPLOAD + 1)
    except OSError as exc:
        raise IngestError("Could not read the file inside the import directory.") from exc


def make_server(store: Store, root: Path | None) -> FastMCP:
    server = FastMCP("Context Compiler", instructions="Compile evidence from trusted local imports and expand sources by ID.")

    @server.tool(structured_output=True)
    def list_documents(limit: Annotated[int, Field(ge=1, le=100)] = 50,
                       offset: Annotated[int, Field(ge=0)] = 0) -> dict[str, Any]:
        """List documents in the local MCP library."""
        return {"documents": store.documents(MCP_OWNER, limit, offset)}

    @server.tool(structured_output=True)
    def import_document(path: Annotated[str, Field(min_length=1, max_length=240)]) -> dict[str, Any]:
        """Import a supported document relative to CC_MCP_ROOT."""
        if root is None:
            raise IngestError("Set CC_MCP_ROOT to a dedicated document import directory first.")
        name, data = read_import(root, path)
        return ingest(store, MCP_OWNER, name, data, IngestOptions())

    @server.tool(structured_output=True)
    def compile_context(document_ids: Ids, query: Query,
                        token_budget: Annotated[int, Field(ge=32, le=32000)] = 1200,
                        retrieval_mode: Mode = "coverage", semantic: bool = True) -> dict[str, Any]:
        """Return budgeted citation-bearing Markdown and a separate recovery manifest."""
        request = CompileRequest(document_ids=document_ids, query=query, token_budget=token_budget,
                                 retrieval_mode=retrieval_mode, semantic=semantic)
        return compile_document_context(store, MCP_OWNER, request)

    @server.tool(structured_output=False)
    def compile_markdown(document_ids: Ids, query: Query,
                         token_budget: Annotated[int, Field(ge=32, le=32000)] = 1200,
                         retrieval_mode: Mode = "coverage", semantic: bool = True) -> str:
        """Return only the token-bounded Markdown as MCP text, with no recovery metadata."""
        result = compile_context(document_ids, query, token_budget, retrieval_mode, semantic)
        return result["markdown"]

    @server.tool(structured_output=True)
    def expand_section(chunk_id: ChunkId) -> dict[str, Any]:
        """Recover one named chunk from a previously imported local document."""
        return store.expand(MCP_OWNER, chunk_id).model_dump()

    @server.tool(structured_output=True)
    def search_context(document_ids: Ids, query: Query, limit: Annotated[int, Field(ge=1, le=50)] = 12,
                       retrieval_mode: Mode = "coverage", semantic: bool = True) -> dict[str, Any]:
        """Rank relevant chunks and return previews and their recoverable IDs."""
        return search_documents(store, MCP_OWNER, SearchRequest(
            document_ids=document_ids, query=query, retrieval_mode=retrieval_mode, semantic=semantic), limit)

    @server.tool(structured_output=True)
    def get_document_metadata(document_id: DocumentId) -> dict[str, Any]:
        """Return metadata for an imported document."""
        return store.document(MCP_OWNER, document_id)

    return server


def main():
    root = os.getenv("CC_MCP_ROOT")
    make_server(Store(DATA / "context.sqlite3"), Path(root) if root else None).run(transport="stdio")


if __name__ == "__main__":
    main()

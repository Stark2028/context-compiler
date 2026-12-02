from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints


def valid_text(value: str) -> str:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("Text must contain valid Unicode.") from exc
    return value

DocumentId = Annotated[str, StringConstraints(pattern=r"^doc_[a-f0-9]{24}$")]
ChunkId = Annotated[str, StringConstraints(pattern=r"^ch_[a-f0-9]{24}$")]
Query = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=3000), AfterValidator(valid_text)]
Ids = Annotated[list[DocumentId], Field(min_length=1, max_length=12)]
Mode = Literal["coverage", "hybrid", "bm25", "naive"]


class IngestOptions(BaseModel):
    size: int = Field(default=360, ge=96, le=1600)
    overlap: int = Field(default=24, ge=0, le=64)


class SearchRequest(BaseModel):
    document_ids: Ids
    query: Query
    retrieval_mode: Mode = "coverage"
    semantic: bool = True


class CompileRequest(SearchRequest):
    token_budget: int = Field(default=1200, ge=32, le=32_000)
    input_price: float | None = Field(default=None, ge=0, le=10000)


class ExpandRequest(BaseModel):
    chunk_id: ChunkId


class Chunk(BaseModel):
    chunk_id: str
    document_id: str
    heading: str
    content: str
    token_count: int
    section_index: int
    source_location: dict[str, int]
    metadata: dict[str, str | int]


class AgentRequest(CompileRequest):
    cumulative_tokens: int = Field(default=12_000, ge=1000, le=64_000)
    max_expansions: int = Field(default=3, ge=0, le=8)
    deadline_seconds: int = Field(default=60, ge=5, le=180)
    baseline: bool = False


class DurableMemory(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=2000), AfterValidator(valid_text)]
    document_id: DocumentId
    chunk_id: ChunkId


class ModelAccessRequest(BaseModel):
    token: Annotated[str, StringConstraints(min_length=1, max_length=512), AfterValidator(valid_text)]

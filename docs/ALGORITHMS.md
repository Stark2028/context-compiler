# Algorithms

## Conversion and chunking

Use SHA-256 to identify the original bytes and cache the converted Markdown by format and converter version. The chunker recognizes ATX headings, tracks heading hierarchy, and groups paragraphs, pipe tables, and fenced code. Oversized blocks split at safe Unicode boundaries and prefer completed rows or source lines. Tables repeat headers when they fit. Splits of prose use bounded overlap. Citation locations refer to converted Markdown lines, and PDFs retain a page index.

A chunk ID combines its document ID, document ordinal, heading, and content. Repeated input with the same owner, tokenizer, and chunk settings yields identical IDs. Editing the document changes the IDs.

## Retrieval

A BM25 posting stores chunk IDs and term frequency. The implementation uses k1 = 1.2 and b = 0.75, with positive inverse document frequency log(1 + (N − df + 0.5) / (df + 0.5)). Heading terms get an additional occurrence. Query analysis splits a natural-language prompt on question boundaries and common conjunctions. It applies NFKC normalization, case folding, a small stopword list, and CJK bigrams.

Hybrid modes fuse BM25 ranks and a secondary rank with weighted reciprocal rank fusion. Local Sentence Transformers vectors are normalized, so their dot product is cosine similarity. Character trigrams provide a cheap lexical secondary signal when embeddings are unavailable. Both backends are exposed in the result.

## Budgeting and recovery

Coverage-aware selection chooses a candidate based on relevance, newly covered facet strength, unmatched query terms, section diversity, and chunk length. It excludes weak evidence and accounts for near-duplicates while preserving differing numeric terms. It can leave spare capacity. Naive mode includes a prefix of the next chunk if the citation and prefix fit. Other ranking modes select complete chunks.

Every tentative insertion is serialized in source order and counted with the configured tokenizer before acceptance. This handles citation overhead and token merges across Markdown boundaries. The manifest exposes the remaining IDs, scores, reasons, and previews. It is a separate tool result field. An agent that needs the context ceiling should pass only the markdown field as evidence.

With N chunks and T normalized terms, constructing a BM25 index takes O(T) time and space. Scoring takes time proportional to the posting lists of the query's distinct terms. Sorting candidates takes O(N log N). With K accepted chunks, the current greedy selector can resort the remaining candidates K times and serialize up to N proposed combinations. The bounded default is practical for small collections. A persistent index, incremental scoring, and bounded candidate heaps are appropriate for large collections.

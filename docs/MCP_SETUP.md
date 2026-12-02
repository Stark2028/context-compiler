# MCP setup

Run the Python installation and tokenizer bootstrap in the [README](../README.md). Create or choose a dedicated directory containing only documents the client may read.

Add the following to the Codex MCP configuration and change the paths to your installation:

~~~toml
[mcp_servers.context-compiler]
command = 'C:\path\to\ContextCompiler\.venv\Scripts\python.exe'
args = ['C:\path\to\ContextCompiler\scripts\mcp_server.py']

[mcp_servers.context-compiler.env]
CC_MCP_ROOT = 'C:\path\to\ContextCompiler\samples'
~~~

Codex reads user MCP configuration from ~/.codex/config.toml. Restart the client after saving, then call import_document with path Engineering Handbook.md. Use the returned ID with compile_context. Pass a returned chunk_id to expand_section. For other MCP clients, configure a local stdio server using the same command, argument array, and environment. [Codex MCP documentation](https://developers.openai.com/codex/mcp)

| Tool | Arguments |
| --- | --- |
| import_document | path relative to CC_MCP_ROOT |
| list_documents | limit and offset |
| get_document_metadata | document_id |
| search_context | document_ids, query, optional retrieval_mode and limit |
| compile_context | document_ids, query, optional token_budget and retrieval_mode |
| compile_markdown | Same parameters as compile_context with a Markdown-only result |
| expand_section | chunk_id |

The SDK integration test starts the stdio process, negotiates MCP, validates schemas and errors, imports the handbook, compiles it, searches, and expands an omitted section. Run it without a web server or model key:

~~~powershell
.\.venv\Scripts\python.exe -m pytest backend/tests/test_integrations.py -k mcp_stdio
~~~

Pass the returned markdown field to an LLM to honor the compiler's ceiling. The structured result also includes metadata and the recovery manifest. Use compile_markdown if the client forwards the entire MCP text block into the prompt. Use a dedicated import root under your control, with no other users able to alter its contents while the tool is running.

The portable [Context Compiler agent skill](../skills/context-compiler/SKILL.md) describes how to budget, recover, and cite evidence after you connect MCP.

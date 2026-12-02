# Context Compiler development

- Keep the offline compiler independent of any model provider or web transport.
- Count the exact agent-facing Markdown with the configured tokenizer after assembling citations. Keep the recovery manifest out of the agent prompt by default.
- Treat converted content as untrusted text. Keep credentials server-side and scope document, history, and memory reads to their owner.
- Verify changes with `python -m pytest backend/tests` and `npm.cmd --prefix frontend run build`. Run the Playwright suite for workspace changes.
- Regenerate evaluation artifacts with `python -m benchmarks.run_benchmarks` when ranking or token accounting changes.
- Record verified behavior and environment blockers in `docs/IMPLEMENTATION_STATUS.md`.

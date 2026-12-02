# Shared deterministic rules core

The balance lab and the eventual game share a single deterministic, pure-Python rules core (`crucible_core`) with no third-party runtime dependencies and no per-simulation LLM calls. AI is used only to inspect compact summaries and outlier **Replays**, never to adjudicate rules or play out batches.

## Considered Options

- **Separate balance simulator fork:** Rejected because rules drift between the simulator and the real game invalidates every balance conclusion.
- **Per-simulation LLM adjudication or bot calls:** Rejected for cost, latency, non-determinism, and inability to verify results via exact **Replay**.

## Consequences

- Every new mechanic must be modeled explicitly in structured data and validated strictly—unsupported fields or keywords reject rather than approximate silently.
- Deterministic combat **Encounters** and future seeded matches are reproducible across machines and portable Windows builds without external services or API keys.

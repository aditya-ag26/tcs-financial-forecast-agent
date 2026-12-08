# Sprint 3: QualitativeAnalysisTool (RAG) and MarketDataTool

**Goal:** let the agent ask focused questions of 2–3 earnings-call transcripts and get back grounded, attributed findings. Add live market context as the optional bonus tool.

## Scope

| # | Item | Status |
|---|------|--------|
| 3.1 | Speaker-aware chunking: strips headers and footers, splits by speaker turn, tags prepared remarks vs Q&A | Done |
| 3.2 | Local embeddings through FastEmbed (`BAAI/bge-small-en-v1.5`), with a hashing fallback for offline use | Done |
| 3.3 | Vector index (LangChain `InMemoryVectorStore`), persisted to disk and keyed by the corpus fingerprint | Done |
| 3.4 | Per-quarter retrieval: top-k from **each** quarter, so recurring themes can be spotted | Done |
| 3.5 | LLM analysis into a typed schema: themes, sentiment, forward-looking statements, risks, opportunities | Done |
| 3.6 | Grounding pass: drop items citing unknown excerpts, and forward-looking statements whose words don't match the cited excerpt | Done |
| 3.7 | Deterministic lexicon tone per quarter as a cross-check on the LLM's sentiment | Done |
| 3.8 | `market_data` tool: Yahoo Finance chart API, 1m/3m returns, 52-week range, fails soft | Done |
| 3.9 | Tests: 14 new, 55 in total | Done |

## RAG design choices

| Choice | Why |
|--------|-----|
| Chunk by speaker turn | Attribution matters: "the CFO expects margin pressure" carries more weight than an analyst's question. Mixed-speaker chunks lose that. |
| Top-k *per quarter* instead of global top-k | Global top-k tends to return 8 chunks from the one transcript that uses the query's words most. Per-quarter retrieval is what makes "recurring across quarters" answerable. |
| In-memory store, persisted as JSON | About 3 transcripts make about 150–300 chunks. A vector database server would add setup steps for reviewers and no benefit at this scale. The store sits behind `TranscriptIndex`, so switching to FAISS or pgvector touches one file. |
| Local embeddings | No second API key, and transcripts never leave the machine for embedding. |
| Grounding by content-word overlap (≥ 45%) | Cheap and deterministic. It catches the typical failure: a plausible but invented "guidance" line attached to a real chunk id. |
| Lexicon tone next to LLM sentiment | When the two disagree, the agent is told to say so instead of silently picking one. |

## Example tool output (shape)

```json
{
  "query": "margin levers and headwinds",
  "themes": [{"theme": "Wage-hike impact on margins", "quarters": ["Q1 FY27", "Q2 FY27"],
              "evidence_chunk_ids": ["2026-06#004", "2026-09#007"], "summary": "..."}],
  "sentiment": {"label": "cautiously_optimistic", "score": 0.3, "rationale": "..."},
  "forward_looking_statements": [{"statement": "...", "quarter": "Q2 FY27", "speaker": "Samir Seksaria",
                                  "chunk_id": "2026-09#007", "grounded": true}],
  "risks": [{"description": "Currency volatility", "chunk_id": "2026-09#007", "quarter": "Q2 FY27"}],
  "lexicon_tone": {"Q1 FY27": -0.21, "Q2 FY27": 0.18},
  "dropped_ungrounded": 1
}
```

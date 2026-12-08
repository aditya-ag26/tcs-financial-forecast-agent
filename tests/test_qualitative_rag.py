import json

import pytest

from app.core.periods import Period
from app.ingestion.corpus import DocumentCorpus
from app.rag.analyzer import analyze, overlap_ratio
from app.rag.chunking import chunk_transcript, split_turns, strip_boilerplate
from app.rag.embeddings import HashingEmbeddings, build_embeddings
from app.rag.lexicon import tone_score
from app.rag.vector_index import TranscriptIndex
from app.tools.qualitative_analysis import build_qualitative_tool
from tests.fakes import FakeStructuredLLM
from tests.fixtures.samples import TRANSCRIPT_Q1, TRANSCRIPT_Q2

Q1, Q2 = Period(2026, 6), Period(2026, 9)


@pytest.fixture
def index():
    corpus = DocumentCorpus()
    corpus.add_local_text("transcript", Q2, TRANSCRIPT_Q2, url="https://x/q2.pdf")
    corpus.add_local_text("transcript", Q1, TRANSCRIPT_Q1, url="https://x/q1.pdf")
    return TranscriptIndex(corpus, HashingEmbeddings()).ensure()


def test_split_turns_attributes_speakers_and_sections():
    turns = split_turns(TRANSCRIPT_Q2)
    speakers = [t[0] for t in turns]
    assert "K Krithivasan" in speakers and "Samir Seksaria" in speakers
    assert turns[-1][1] == "q_and_a"
    assert turns[1][1] == "prepared_remarks"


def test_strip_boilerplate_removes_repeated_headers_and_page_numbers():
    pages = [f"TCS Earnings Call Transcript\nbody text {i}\nPage {i} of 4" for i in range(4)]
    cleaned = strip_boilerplate(pages)
    assert "TCS Earnings Call Transcript" not in cleaned
    assert "Page 2 of 4" not in cleaned
    assert "body text 3" in cleaned


def test_chunks_carry_metadata_and_never_mix_speakers():
    chunks = chunk_transcript([TRANSCRIPT_Q2], Q2, "src", chunk_size=300, overlap=30)
    assert all(c.metadata["quarter"] == "Q2 FY27" for c in chunks)
    assert len({c.metadata["chunk_id"] for c in chunks}) == len(chunks)
    cfo = [c for c in chunks if c.metadata["speaker"] == "Samir Seksaria"]
    assert cfo and all("Krithivasan" not in c.page_content for c in cfo)


def test_index_search_returns_hits_from_every_quarter(index):
    hits = index.search("operating margin wage hikes", k_per_quarter=2)
    assert {h.metadata["quarter"] for h in hits} == {"Q1 FY27", "Q2 FY27"}


def test_index_is_persisted_and_reloaded(index):
    reloaded = TranscriptIndex(index.corpus, HashingEmbeddings()).ensure()
    assert set(reloaded.chunks) == set(index.chunks)


def test_build_embeddings_hashing_mode():
    assert isinstance(build_embeddings("hashing"), HashingEmbeddings)


def test_lexicon_tone():
    assert tone_score("strong growth and robust demand") > 0.9
    assert tone_score("decline and headwinds amid uncertainty") < -0.9
    assert tone_score("the cat sat") == 0.0


def test_overlap_ratio():
    assert overlap_ratio("deal pipeline is healthy", "our deal pipeline is healthy today") == 1.0
    assert overlap_ratio("revenue will double", "margins were stable") == 0.0


def _findings_for(index):
    ids = list(index.chunks)
    margin_chunk = next(c for c, d in index.chunks.items() if "aspirational band" in d.page_content)
    return {
        "themes": [
            {"theme": "AI demand", "quarters": ["Q2 FY27"], "evidence_chunk_ids": [ids[0], "bogus#999"],
             "summary": "AI-led transformation demand"},
            {"theme": "Invented", "quarters": ["Q2 FY27"], "evidence_chunk_ids": ["nope#1"], "summary": "x"},
        ],
        "sentiment": {"label": "cautiously_optimistic", "score": 0.3, "rationale": "growth expected in H2"},
        "forward_looking_statements": [
            {"statement": "committed to aspirational margin band of 26-28% over the medium term",
             "quarter": "?", "chunk_id": margin_chunk},
            {"statement": "revenue will triple next year thanks to quantum computing",
             "quarter": "?", "chunk_id": margin_chunk},
        ],
        "risks": [{"description": "Currency volatility", "chunk_id": margin_chunk},
                  {"description": "Made up", "chunk_id": "missing#0"}],
        "opportunities": [],
    }


def test_analyze_grounds_llm_output(index):
    docs = list(index.chunks.values())
    llm = FakeStructuredLLM({"_LLMFindings": _findings_for(index)})
    result = analyze(llm, "margin outlook", docs)
    assert [t.theme for t in result.themes] == ["AI demand"]
    assert result.themes[0].evidence_chunk_ids == [docs[0].metadata["chunk_id"]]
    assert len(result.forward_looking_statements) == 1  # quantum-computing claim dropped
    assert result.forward_looking_statements[0].quarter == "Q2 FY27"
    assert [r.description for r in result.risks] == ["Currency volatility"]
    assert result.dropped_ungrounded == 3  # invented theme, quantum claim, made-up risk
    assert "[" in llm.prompts[0] and "Samir Seksaria" in llm.prompts[0]


def test_qualitative_tool_end_to_end(index):
    llm = FakeStructuredLLM({"_LLMFindings": _findings_for(index)})
    tool = build_qualitative_tool(index, lambda: llm)
    out = json.loads(tool.invoke({"query": "margin outlook"}))
    assert out["sentiment"]["label"] == "cautiously_optimistic"
    assert set(out["lexicon_tone"]) == {"Q1 FY27", "Q2 FY27"}


def test_qualitative_tool_without_transcripts():
    empty = TranscriptIndex(DocumentCorpus(), HashingEmbeddings())
    tool = build_qualitative_tool(empty, lambda: None)
    assert "error" in json.loads(tool.invoke({"query": "demand"}))

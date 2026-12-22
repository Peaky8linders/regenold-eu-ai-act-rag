"""R481 - the graph-context budget trims a block by whole lines; VALID COORDINATES lists every provision.

Two defects R480 recorded as open, reproduced on the dispatched Stage-2 user message
(``docs/measurements/r481/capture.py`` + ``analyse.py``, offline):

* ``kg_context._budget_context_parts`` DROPPED whole graph blocks instead of trimming them:
  on 65 of the 78 released questions that reach Stage-2 (83 of 135 in a seeded pool
  sample) the KNOWLEDGE-GRAPH PROVISION STRUCTURE block never reached the message, and on 9
  (pool: 6) the CROSS-REGULATORY MAPPINGS block did not either. Two causes. A block that
  had to be trimmed came back ``.strip()``-ed from ``_fit_complete_lines``, so the
  reordering step (``p.startswith(candidate[:40])``, with every block starting "\\n")
  could not find it and lost it; and the first over-budget block in a pool took all of
  that pool's budget, so a small block after it got nothing. Not one block was ever
  delivered trimmed.
* ``_valid_coordinate_line`` read heads only from prose mentions written "Article N",
  while the reference block lists every provision as "[kb-...-Art. N]". The first listed
  provision was missing from the line on 18 of 78 released messages (14 of them have
  paragraph ranges); 346 of 712 listed provisions with ranges were missing.

``REGENOLD_KG_BUDGET_TRIM`` and ``REGENOLD_COORD_MAP_LISTED`` are opt-ins: the live A/B measured the
first costing gold references, and the second did not clear its rule (CHECKPOINT section 5). Both are
in ``_engine_cache_key``; off is the old behaviour exactly.
"""
from __future__ import annotations

import os
from unittest.mock import patch

os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import SecretStr  # noqa: E402

import app.engines._graph_rag_impl as impl  # noqa: E402
import app.engines.kg_context as kg  # noqa: E402
from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.routes.regenold import _engine_cache_key  # noqa: E402

BUDGET = "REGENOLD_KG_BUDGET_TRIM"
COORDS = "REGENOLD_COORD_MAP_LISTED"
STRUCTURE = "KNOWLEDGE-GRAPH PROVISION STRUCTURE"
SUBPOINTS = "KNOWLEDGE-GRAPH SUB-POINT DETAIL"
CROSS_REG = "KNOWLEDGE-GRAPH CROSS-REGULATORY MAPPINGS"
RECITALS = "KNOWLEDGE-GRAPH RECITAL ANCHORS"


def _block(title: str, lines: int, width: int = 120, tag: str = "line") -> str:
    """A graph block shaped like ``render_kg_context``'s: leading newline, header, item lines."""
    body = "\n".join(f"- {tag} {i:03d} " + "x" * width for i in range(lines))
    return f"\n{title} (non-citable context):\n{body}"


def _header(block: str) -> str:
    return block.strip().splitlines()[0]


def _content_lines(block: str) -> list[str]:
    return block.strip().splitlines()[1:]


# --- the budget ---------------------------------------------------------------------------


def test_an_over_budget_block_is_trimmed_not_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    """Released row 35's shape: a 30k structure block, a 5k sub-point block, a mapping."""
    monkeypatch.setenv(BUDGET, "1")
    structure = _block(STRUCTURE, 230)
    subpoints = _block(SUBPOINTS, 38)
    cross_reg = _block(CROSS_REG, 2, width=60)
    out, trimmed = kg._budget_context_parts([structure, subpoints, cross_reg], 16000)
    headers = [_header(b) for b in out]
    assert headers == [_header(structure), _header(subpoints), _header(cross_reg)]
    assert trimmed
    kept = out[0]
    assert len(kept) < len(structure)
    assert _content_lines(kept), "a trimmed block keeps at least its first item"
    assert _content_lines(kept) == _content_lines(structure)[: len(_content_lines(kept))], (
        "trimmed by whole lines, from the top"
    )
    assert sum(len(b) for b in out) <= 16000


def test_a_small_block_after_a_large_one_is_kept_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(BUDGET, "1")
    structure = _block(STRUCTURE, 230)
    cross_reg = _block(CROSS_REG, 2, width=60)
    out, _ = kg._budget_context_parts([structure, _block(SUBPOINTS, 38), cross_reg], 16000)
    assert cross_reg in out


def test_a_trimmed_block_keeps_its_leading_separator(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every block the renderer builds starts with a newline; the joined evidence relies on it."""
    monkeypatch.setenv(BUDGET, "1")
    out, _ = kg._budget_context_parts([_block(STRUCTURE, 230), _block(SUBPOINTS, 38)], 16000)
    assert all(b.startswith("\n") for b in out)


def test_reserved_blocks_share_their_budget_instead_of_the_first_taking_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(BUDGET, "1")
    big = _block(SUBPOINTS, 200)
    small = _block(RECITALS, 3, width=80)
    out, _ = kg._budget_context_parts([big, small], 8000)
    assert [_header(b) for b in out] == [_header(big), _header(small)]
    assert small in out


@pytest.mark.parametrize("limit", [1200, 2000, 4000, 8000, 16000, 26000])
def test_the_budget_holds_and_the_order_is_kept(monkeypatch: pytest.MonkeyPatch, limit: int) -> None:
    monkeypatch.setenv(BUDGET, "1")
    parts = [
        _block(STRUCTURE, 230),
        _block(SUBPOINTS, 38),
        _block(CROSS_REG, 2, width=60),
        _block(RECITALS, 12, width=200),
    ]
    out, _ = kg._budget_context_parts(parts, limit)
    assert len("\n".join(out)) <= limit
    order = [_header(p) for p in parts]
    assert [_header(b) for b in out] == [h for h in order if h in {_header(b) for b in out}]
    for block in out:
        source = next(p for p in parts if _header(p) == _header(block))
        assert set(_content_lines(block)) <= set(_content_lines(source))


def test_under_budget_input_is_returned_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    parts = [_block(STRUCTURE, 10), _block(SUBPOINTS, 5), _block(CROSS_REG, 2, width=60)]
    for value in (None, "0"):
        if value is None:
            monkeypatch.setenv(BUDGET, "1")
        else:
            monkeypatch.setenv(BUDGET, value)
        assert kg._budget_context_parts(parts, 16000) == (parts, False)


def test_the_switch_restores_the_dropping_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tripwire on the defect: ``=0`` is the pre-R481 function, which loses the trimmed block."""
    monkeypatch.setenv(BUDGET, "0")
    structure = _block(STRUCTURE, 230)
    cross_reg = _block(CROSS_REG, 2, width=60)
    out, _ = kg._budget_context_parts([structure, _block(SUBPOINTS, 38), cross_reg], 16000)
    headers = [_header(b) for b in out]
    assert _header(structure) not in headers
    assert _header(cross_reg) not in headers


@pytest.mark.parametrize("value", [None, "", "garbage", "0", "off"])
def test_the_trim_is_an_opt_in(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    """The live A/B measured the trimmed structure block costing gold references (7 rows to 0, p = 0.016)."""
    if value is None:
        monkeypatch.delenv(BUDGET, raising=False)
    else:
        monkeypatch.setenv(BUDGET, value)
    parts = [_block(STRUCTURE, 300), _block(SUBPOINTS, 38), _block(RECITALS, 10), _block(CROSS_REG, 2, width=60)]
    out, trimmed = kg._budget_context_parts(parts, 16000)
    assert (out, trimmed) == kg._budget_context_parts_r323(parts, 16000)
    assert STRUCTURE not in "".join(out)


@pytest.mark.parametrize("value", ["1", "true", "YES", "on"])
def test_the_trim_can_be_turned_on(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv(BUDGET, value)
    out, _ = kg._budget_context_parts([_block(STRUCTURE, 300), _block(CROSS_REG, 2, width=60)], 16000)
    assert STRUCTURE in "".join(out)


def test_render_kg_context_keeps_the_mapping_beside_a_long_structure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(BUDGET, "1")
    monkeypatch.setattr(
        kg,
        "fetch_provision_hierarchy",
        lambda _refs: [
            {"id": f"article_{n}", "cite": f"Article {n}", "title": "Title",
             "units": [{"num": str(i), "text": "operative text " * 55} for i in range(1, 7)]}
            for n in range(6, 20)
        ],
    )
    monkeypatch.setattr(
        kg,
        "fetch_subpoint_detail",
        lambda _refs: [{"cite": "Article 10", "para": "2", "letter": "f", "text": "bias examination " * 20}],
    )
    monkeypatch.setattr(
        kg,
        "fetch_cross_regulatory_context",
        lambda _refs: [{"cite": "Article 10", "framework": "GDPR", "ref": "GDPR Art. 35", "topic": "Data Governance"}],
    )
    monkeypatch.setattr(kg, "fetch_recital_anchors", lambda _refs: [])
    monkeypatch.setattr(kg, "_render_semantic_layers", lambda _q, _refs: [])
    rendered = "\n".join(kg.render_kg_context(["Article 10"]))
    assert STRUCTURE in rendered
    assert CROSS_REG in rendered
    assert "GDPR Art. 35" in rendered


def test_a_sub_heading_with_nothing_under_it_is_not_sent() -> None:
    block = "\nKNOWLEDGE-GRAPH X (non-citable):\n- Article 9 (Risk):\n  1. " + "a" * 40 + "\n- Article 10 (Data):\n  1. " + "b" * 400
    out = kg._fit_whole_lines(block, 130)
    assert out.endswith("a" * 40)
    assert "Article 10" not in out


def test_a_header_is_never_sent_without_an_item() -> None:
    block = "\nKNOWLEDGE-GRAPH X (non-citable):\n- " + "a" * 400
    assert kg._fit_whole_lines(block, 200) == ""


def test_what_the_reserved_blocks_leave_goes_to_the_others(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(BUDGET, "1")
    recitals, structure = _block(RECITALS, 4), _block(STRUCTURE, 400)
    out, _ = kg._budget_context_parts([structure, recitals], 16000)
    assert recitals in out
    assert sum(map(len, out)) > 15500, "the 8,000-char reserve must not stay unused"


def test_what_the_others_leave_goes_to_the_reserved_blocks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(BUDGET, "1")
    cross_reg, recitals = _block(CROSS_REG, 2, width=60), _block(RECITALS, 400)
    out, _ = kg._budget_context_parts([cross_reg, recitals], 16000)
    assert cross_reg in out
    assert sum(map(len, out)) > 15500, "the half the others did not need must not stay unused"


def _trace_notes_for_a_long_structure(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The kg_context trace note for a 14-article structure block beside a short mapping."""
    from app.integrations.regenold import reasoning_trace as rt

    monkeypatch.setattr(
        kg,
        "fetch_provision_hierarchy",
        lambda _refs: [
            {"id": f"article_{n}", "cite": f"Article {n}", "title": "Title",
             "units": [{"num": str(i), "text": "operative text " * 55} for i in range(1, 7)]}
            for n in range(6, 20)
        ],
    )
    monkeypatch.setattr(kg, "fetch_subpoint_detail", lambda _refs: [])
    monkeypatch.setattr(
        kg,
        "fetch_cross_regulatory_context",
        lambda _refs: [{"cite": "Article 10", "framework": "GDPR", "ref": "GDPR Art. 35", "topic": "Data Governance"}],
    )
    monkeypatch.setattr(kg, "fetch_recital_anchors", lambda _refs: [])
    monkeypatch.setattr(kg, "_render_semantic_layers", lambda _q, _refs: [])
    trace = rt.activate()
    try:
        kg.render_kg_context(["Article 10"])
    finally:
        rt.deactivate()
    return [n for n in trace.notes if n.startswith("kg_context")]


def test_the_trace_says_a_block_was_trimmed_not_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    """The note read ``dropped_over_budget=True`` whenever the budget cut anything; now nothing is dropped."""
    monkeypatch.setenv(BUDGET, "1")
    notes = _trace_notes_for_a_long_structure(monkeypatch)
    assert len(notes) == 1
    assert "dropped_over_budget" not in notes[0]
    assert "over_budget trimmed=1 dropped=0" in notes[0]


def test_the_legacy_trace_note_is_unchanged_when_the_switch_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(BUDGET, "0")
    notes = _trace_notes_for_a_long_structure(monkeypatch)
    assert len(notes) == 1
    assert notes[0].endswith(" dropped_over_budget=True")


# --- VALID COORDINATES --------------------------------------------------------------------

_LISTED_BLOCK = """APPLICABLE OBLIGATIONS (3):
- [kb-conformity-Art. 42] Adds two further presumptions of conformity beyond Arts. 40-41: Art. 42(1) covers data. (Article: Art. 42)
- [kb-transparency-Art. 50] Art. 50: Transparency obligations split by actor. (Article: Art. 50)
- [kb-xref-risk_mgmt-Annex III] Eight high-risk AREAS; see Article 9 for risk management. (Article: Annex III)
- [Recital 132] Certain AI systems intended to interact with natural persons.
- [kb-xref-tech_docs-Art. 16] Providers of high-risk AI systems must ensure compliance. (Article: Art. 16)
"""


def test_every_listed_provision_gets_its_range(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(COORDS, "1")
    monkeypatch.delenv("REGENOLD_COORD_MAP_PROMPT", raising=False)
    line = impl._valid_coordinate_line(_LISTED_BLOCK)
    assert "Article 42 -> .1-.2" in line
    assert "Article 50 -> .1-.7" in line
    assert "Annex III -> .1-.8" in line


def test_a_listed_annex_past_the_prose_cap_is_still_named(monkeypatch: pytest.MonkeyPatch) -> None:
    """The prose heads stop at ten, so only the item label can put this annex on the line."""
    monkeypatch.setenv(COORDS, "1")
    prose = " ".join(f"See Article {n}." for n in (5, 6, 9, 10, 11, 12, 13, 14, 15, 26, 27))
    line = impl._valid_coordinate_line(f"- [kb-a-Art. 50] {prose}\n- [kb-xref-x-Annex III] Eight areas.\n")
    assert "Annex III -> .1-.8" in line


def test_the_listed_provisions_come_first_in_block_order(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(COORDS, "1")
    line = impl._valid_coordinate_line(_LISTED_BLOCK)
    assert line.index("Article 42 ->") < line.index("Article 50 ->") < line.index("Annex III ->")
    assert line.index("Annex III ->") < line.index("Article 9 ->")


def test_a_prose_mention_the_old_line_listed_is_still_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(COORDS, "1")
    assert "Article 9 -> .1-.10" in impl._valid_coordinate_line(_LISTED_BLOCK)


def test_a_recital_or_a_provision_without_numbered_paragraphs_gets_no_range(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Article 16 has points (a) to (l) and no numbered paragraph; the line states ranges only."""
    monkeypatch.setenv(COORDS, "1")
    line = impl._valid_coordinate_line(_LISTED_BLOCK)
    assert "Recital" not in line.split(":", 1)[1]
    assert "Article 16 ->" not in line


def test_more_than_ten_listed_provisions_are_all_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(COORDS, "1")
    heads = [9, 10, 11, 12, 13, 14, 15, 17, 18, 19, 20, 26, 27, 50]
    block = "\n".join(f"- [kb-x-Art. {n}] Summary. (Article: Art. {n})" for n in heads)
    line = impl._valid_coordinate_line(block)
    for n in heads:
        assert f"Article {n} ->" in line, n


def test_the_prose_cap_still_holds_for_prose_only_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(COORDS, "1")
    line = impl._valid_coordinate_line(" ".join(f"Article {n}" for n in range(1, 60)))
    assert line.count("->") <= 10


def test_the_new_line_is_a_superset_of_the_old_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(COORDS, "0")
    old = impl._valid_coordinate_line(_LISTED_BLOCK)
    monkeypatch.setenv(COORDS, "1")
    new = impl._valid_coordinate_line(_LISTED_BLOCK)
    old_parts = old.split(": ", 1)[1].strip().rstrip(".").split("; ")
    new_parts = new.split(": ", 1)[1].strip().rstrip(".").split("; ")
    assert set(old_parts) < set(new_parts)


def test_the_switch_restores_the_prose_only_line(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tripwire on the defect: ``=0`` reads prose mentions only and misses "Art. 42"."""
    monkeypatch.setenv(COORDS, "0")
    line = impl._valid_coordinate_line(_LISTED_BLOCK)
    assert "Article 42 ->" not in line
    assert "Article 50 ->" not in line


@pytest.mark.parametrize("value", [None, "", "garbage", "0", "off"])
def test_the_listed_line_is_an_opt_in(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    """The live repeat did not clear the rule fixed in advance (gold heads dropped 25 -> 27, p = 0.69)."""
    monkeypatch.setenv(COORDS, "0")
    old = impl._valid_coordinate_line(_LISTED_BLOCK)
    if value is None:
        monkeypatch.delenv(COORDS, raising=False)
    else:
        monkeypatch.setenv(COORDS, value)
    assert impl._valid_coordinate_line(_LISTED_BLOCK) == old
    assert "Article 42 ->" not in old


@pytest.mark.parametrize("value", ["1", "true", "YES", "on"])
def test_the_listed_line_can_be_turned_on(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv(COORDS, value)
    assert "Article 42 ->" in impl._valid_coordinate_line(_LISTED_BLOCK)


def test_the_coordinate_master_switch_still_turns_the_line_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(COORDS, "1")
    monkeypatch.setenv("REGENOLD_COORD_MAP_PROMPT", "0")
    assert impl._valid_coordinate_line(_LISTED_BLOCK) == ""


# --- the cache key ------------------------------------------------------------------------


@pytest.mark.parametrize("flag", [BUDGET, COORDS])
def test_each_switch_is_in_the_cache_key(monkeypatch: pytest.MonkeyPatch, flag: str) -> None:
    question = "What do I need to do to comply as a provider?"
    monkeypatch.setenv(flag, "0")
    off = _engine_cache_key(question, None)
    monkeypatch.setenv(flag, "1")
    assert _engine_cache_key(question, None) != off


# --- the dispatched message ---------------------------------------------------------------

_KEY = "regenold-r481-eval-key"
#: Seeded pool sample row p27 (seed 20261221): both defects on the offline message.
PROVIDER_QUESTION = "What do I need to do to comply as a provider?"


@pytest.fixture
def _client():
    prev = settings.regenold.api_key
    settings.regenold.api_key = SecretStr(_KEY)
    try:
        with TestClient(app, headers={"X-Regenold-Api-Key": _KEY}) as c:
            yield c
    finally:
        settings.regenold.api_key = prev


def _dispatched(client: TestClient, monkeypatch: pytest.MonkeyPatch, **flags: str | None) -> str:
    for name, value in flags.items():
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    monkeypatch.setenv("P2P_GRAPH_RAG_ENABLE_STAGE2", "1")
    monkeypatch.setenv("REGENOLD_STAGE2_MIN_CONFIDENCE", "0")
    monkeypatch.setenv("REGENOLD_QUERY_DENOISER", "0")
    monkeypatch.setenv("REGENOLD_EXTERNAL_EMBEDDINGS", "0")
    monkeypatch.delenv("P2P_GRAPH_RAG_PROVIDER", raising=False)
    seen: dict = {}

    def fake(*_args, **kwargs):
        seen.update(kwargs)
        return "Article 16 lists the provider obligations for high-risk AI systems."

    with patch("app.llm.openai_wrapper_provider.is_openai_wrapper_enabled", return_value=True), \
            patch("app.engines.graph_rag._openai_wrapper_complete_for_graph_rag", side_effect=fake):
        response = client.post(
            "/api/v1/regenold/eu-ai-act/ask", json=[{"role": "user", "content": PROVIDER_QUESTION}]
        )
    assert response.status_code == 200, response.text
    return str(seen.get("user", ""))


def test_the_dispatched_message_carries_every_graph_block(_client, monkeypatch) -> None:
    on = _dispatched(_client, monkeypatch, **{BUDGET: "1"})
    off = _dispatched(_client, monkeypatch, **{BUDGET: "0"})
    assert STRUCTURE not in off, "the defect this round fixes; if this fails, re-measure the reach"
    assert STRUCTURE in on
    assert CROSS_REG in on


def _listed_heads_with_ranges(message: str) -> list[str]:
    import re

    from app.data.provision_coordinates import PROVISION_COORDINATES

    refs = message[message.index("EU AI ACT REFERENCES:"):message.index("VALID COORDINATES")]
    heads: list[str] = []
    for match in re.finditer(r"^- \[[^\]]*?(?:Art\.\s*(\d{1,3})|Annex\s+([IVX]+))\]", refs, re.M):
        head = f"Article {match.group(1)}" if match.group(1) else f"Annex {match.group(2)}"
        if head not in heads and any(c.startswith(head + ".") for c in PROVISION_COORDINATES):
            heads.append(head)
    return heads


def test_the_coordinate_map_reads_the_engine_block(_client, monkeypatch) -> None:
    """R460's property under the R481 defaults: the map is built from the engine block,
    never from the copy the evidence minifier embeds. The witness: a minifier that keeps
    nothing of the block would leave the map empty if the map read its output."""
    import app.engines.evidence_bundle as evidence_bundle

    stub = "MINIFIED EVIDENCE"
    assert impl._valid_coordinate_line(stub) == ""
    monkeypatch.setattr(evidence_bundle, "minify_evidence_block", lambda _block: stub)
    message = _dispatched(_client, monkeypatch, **{COORDS: "1", BUDGET: "1"})
    assert f"EU AI ACT REFERENCES:\n{stub}\n\n" in message
    line = message[message.index("VALID COORDINATES"):].split("\n", 1)[0]
    assert line.count("->") >= 3


def test_the_dispatched_coordinate_line_names_every_listed_provision(_client, monkeypatch) -> None:
    on = _dispatched(_client, monkeypatch, **{COORDS: "1"})
    listed = _listed_heads_with_ranges(on)
    assert listed
    line = on[on.index("VALID COORDINATES"):].split("\n", 1)[0]
    assert [h for h in listed if f"{h} ->" not in line] == []
    off = _dispatched(_client, monkeypatch, **{COORDS: "0"})
    off_line = off[off.index("VALID COORDINATES"):].split("\n", 1)[0]
    assert [h for h in _listed_heads_with_ranges(off) if f"{h} ->" not in off_line], (
        "the defect this round fixes; if this fails, re-measure the reach"
    )

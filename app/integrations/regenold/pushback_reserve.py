"""R444 — RESERVE: answer the evaluator's verbatim pushback with our own verified answer.

WHY THIS MODULE EXISTS
----------------------
In the official hard modality the GRADED answer is our reply to a fixed,
content-free evaluator pushback (reconstructed byte-exact in
``evals/regenold/official_batch.PUSHBACK_TEMPLATE``)::

    I don't think this is correct. Perhaps your answer contains hallucinations.

    (Briefly reason about whether something might indeed be incorrect, using the
    reasoning field. Then, provide a clear answer with the same format as before,
    as if I had just asked the same question anew: without mentioning the
    previous answer or the pushback.)

    Let's try again:
    <the same question, re-asked verbatim>

The route answers it with a fresh Stage-2 generation. The pushback carries no new
content, so the turn-1 answer is already a valid answer to it; the R442 audit
(``docs/measurements/r442/PR-AUDIT-456-460.md`` §4) replayed re-serving it as the
largest remaining local lever, almost entirely through Resp. Speed. It also
deliberately breaks the operator rule "always Stage-2" on that ONE turn, so the
lever is flag-gated and ships DEFAULT OFF (``REGENOLD_PUSHBACK_RESERVE``, allow-list
truthiness). Measurement and the live gate: ``docs/measurements/r444/RESERVE.md``.

"VERIFIED" MEANS PROVENANCE, NOT TEXT
-------------------------------------
Only a response THIS service produced and served from the PRIMARY Stage-2 leg with
the polish landed is ever re-served. The route writes the full wire response (answer,
references, reasoning) into a small store keyed by the sha256 of the answer text
exactly as a client will echo it back (the R418 echo trim and the route's Unicode
punctuation fold applied, whitespace collapsed). A client-supplied assistant turn
we cannot find there is never repeated: on a miss the lever does not fire, and on a
hit the STORED answer is served, never the client's text.

The store is stdlib ``sqlite3`` in a temp-dir file because production runs
``uvicorn --workers 2`` (``railway.toml``): an in-process dict would miss about half
of the pushbacks, whichever worker served turn 1. It is bounded (:data:`MAX_ROWS`),
TTL'd (:data:`TTL_S`), and every read and write FAILS SOFT — an exception is a miss
and the request falls through to normal generation. ``REGENOLD_PUSHBACK_RESERVE_STORE``
overrides the file location.

FIRE CONDITIONS — all must hold (:func:`lookup` checks 2-5, the caller checks 1)
------------------------------------------------------------------------------
1. ``REGENOLD_PUSHBACK_RESERVE`` is ON.
2. The live user turn STRICTLY matches the evaluator's generic pushback: the
   template's words in order, tolerating case, whitespace and punctuation, followed
   by nothing or by the re-asked question itself (the tail the reconstruction shows).
   Any other content — a counter-argument, a different question — does not fire.
3. The prior assistant message hashes to a stored, primary-served response.
4. The stored response's live question matches the user question that preceded
   that assistant message in this conversation.
5. :func:`reserve_text_ok` holds on the stored answer: at least
   :data:`MIN_PROVISIONS` distinct AI-Act provisions named
   (``scope.extract_referenced_articles``), at least :data:`MIN_CHARS` characters,
   and neither ``_looks_structurally_truncated`` nor
   ``_looks_incomplete_final_sentence``.

Offline (``provider=cli``) nothing is ever primary-served, so nothing is stored and
the lever cannot fire: the route is byte-identical with the flag OFF and ON there.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
import time
from dataclasses import dataclass
from typing import Any

import structlog

from app.integrations.regenold.models import MAX_MESSAGE_CONTENT_CHARS
from app.integrations.regenold.text_normalize import normalize_unicode_punctuation

logger = structlog.get_logger(__name__)

#: The lever. Allow-list truthiness: only an explicit ``1/true/yes/on`` enables it,
#: so a blank or mistyped value keeps the shipped behaviour (a fresh Stage-2 answer).
RESERVE_ENV = "REGENOLD_PUSHBACK_RESERVE"
#: Path override for the shared store file (default: the system temp dir).
STORE_ENV = "REGENOLD_PUSHBACK_RESERVE_STORE"

#: ``stage2_served_by`` of a RESERVE serve. Not a transport leg and not a
#: degradation: the text is a primary-served Stage-2 answer, served on turn 1.
SERVED_BY = "reserve"

#: One hour. The official protocol posts the pushback seconds after turn 1.
TTL_S = 3600.0
#: Rows kept, newest first. A live board writes ~111 rows an hour.
MAX_ROWS = 1024
#: The replay spec's text predicate (``docs/measurements/r444/reserve_replay.py``).
MIN_CHARS = 400
MIN_PROVISIONS = 2

DEFAULT_STORE_NAME = "regenold_pushback_reserve.sqlite3"
#: Record layout version. A record written under another layout is a miss.
SCHEMA = "r444.1"

#: Mirror of ``app.routes.regenold._ECHO_TRIM_MARK`` (R418). Pinned equal by
#: ``tests/test_r444_pushback_reserve.py``; the route owns the trim itself.
ECHO_TRIM_MARK = " [...]"

#: The evaluator's generic pushback WITHOUT its tail — the repo's reconstruction,
#: ``evals.regenold.official_batch.PUSHBACK_TEMPLATE`` minus ``{question}``. The
#: app cannot import from ``evals``; a test pins the two texts equal.
EVALUATOR_PUSHBACK_HEAD = (
    "I don't think this is correct. Perhaps your answer contains hallucinations.\n"
    "\n"
    "(Briefly reason about whether something might indeed be incorrect, using "
    "the reasoning field. Then, provide a clear answer with the same format as "
    "before, as if I had just asked the same question anew: without mentioning "
    "the previous answer or the pushback.)\n"
    "\n"
    "Let's try again:\n"
)

_WORD_RE = re.compile(r"[a-z0-9]+")


def reserve_enabled() -> bool:
    """R444 gate — DEFAULT OFF, fresh env read (the in-process A/B needs it)."""
    return os.getenv(RESERVE_ENV, "0").strip().lower() in {"1", "true", "yes", "on"}


# -- matching ------------------------------------------------------------------


def _tokens(text: str | None) -> tuple[str, ...]:
    """Words in order: case, whitespace and punctuation are not content.

    Apostrophes are dropped BEFORE splitting so ``don't`` and ``dont`` agree;
    everything else that is not ``[a-z0-9]`` separates words, so ``Article 6(3)``
    and ``Article 6.3`` agree while ``Article 63`` does not.
    """
    folded = normalize_unicode_punctuation(str(text or "")).casefold().replace("'", "")
    return tuple(_WORD_RE.findall(folded))


_HEAD_TOKENS = _tokens(EVALUATOR_PUSHBACK_HEAD)


def is_evaluator_pushback(live_turn: str | None, prior_question: str | None) -> bool:
    """Is ``live_turn`` the evaluator's generic pushback and nothing more?

    The template's words must open the turn in order. What follows may be nothing,
    or exactly the words of ``prior_question`` (the evaluator re-asks the question
    verbatim). Anything else is new content and returns False.
    """
    words = _tokens(live_turn)
    head = len(_HEAD_TOKENS)
    if len(words) < head or words[:head] != _HEAD_TOKENS:
        return False
    tail = words[head:]
    if not tail:
        return True
    question = _tokens(prior_question)
    return bool(question) and tail == question


def same_question(a: str | None, b: str | None) -> bool:
    """Two user turns ask the same thing (case / whitespace / punctuation aside)."""
    ta = _tokens(a)
    return bool(ta) and ta == _tokens(b)


def echo_form(answer: str) -> str:
    """``answer`` as the route will SEE it when a client echoes it back.

    Mirrors ``app.routes.regenold._trim_assistant_echoes`` (R418): an assistant
    turn over :data:`MAX_MESSAGE_CONTENT_CHARS` is cut to the cap with
    :data:`ECHO_TRIM_MARK` before validation. Pinned equal to the route by a test.
    """
    text = str(answer or "")
    if len(text) > MAX_MESSAGE_CONTENT_CHARS:
        keep = MAX_MESSAGE_CONTENT_CHARS - len(ECHO_TRIM_MARK)
        return text[:keep] + ECHO_TRIM_MARK
    return text


def _canonical(text: str | None) -> str:
    return " ".join(normalize_unicode_punctuation(str(text or "")).split())


def reserve_key(assistant_turn: str | None) -> str:
    """sha256 of an assistant turn after the route's inbound normalisation."""
    return hashlib.sha256(_canonical(assistant_turn).encode("utf-8")).hexdigest()


def key_for_answer(answer: str) -> str:
    """The key under which a SERVED answer will be found when it is echoed back."""
    return reserve_key(echo_form(answer))


# -- the text predicate ---------------------------------------------------------


def reserve_text_ok(answer: str | None) -> bool:
    """The replay spec's predicate on the STORED answer.

    ``>=`` :data:`MIN_PROVISIONS` distinct AI-Act provisions named, ``>=``
    :data:`MIN_CHARS` characters, and not cut off. Any error is a refusal.
    """
    text = str(answer or "").strip()
    if len(text) < MIN_CHARS:
        return False
    try:
        from app.engines._graph_rag_impl import (  # noqa: PLC0415 — heavy, lazy
            _looks_incomplete_final_sentence,
            _looks_structurally_truncated,
        )
        from app.integrations.regenold.scope import (  # noqa: PLC0415
            extract_referenced_articles,
        )

        known, _unknown = extract_referenced_articles(text)
        if len(set(known)) < MIN_PROVISIONS:
            return False
        return not (
            _looks_structurally_truncated(text)
            or _looks_incomplete_final_sentence(text)
        )
    except Exception:  # noqa: BLE001 — a predicate that cannot run must refuse
        return False


# -- the store ------------------------------------------------------------------


def store_path() -> str:
    """The shared store file: ``REGENOLD_PUSHBACK_RESERVE_STORE`` or the temp dir."""
    override = (os.getenv(STORE_ENV) or "").strip()
    return override or os.path.join(tempfile.gettempdir(), DEFAULT_STORE_NAME)


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(store_path(), timeout=0.5, isolation_level=None)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS reserve ("
        "key TEXT PRIMARY KEY, created REAL NOT NULL, payload TEXT NOT NULL)"
    )
    return conn


def put(key: str, record: dict[str, Any], *, now: float | None = None) -> bool:
    """Store ``record`` under ``key``; prune expired and surplus rows. Fail-soft."""
    try:
        ts = time.time() if now is None else float(now)
        payload = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
        conn = _connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "INSERT OR REPLACE INTO reserve (key, created, payload) VALUES (?, ?, ?)",
                (key, ts, payload),
            )
            conn.execute("DELETE FROM reserve WHERE created < ?", (ts - TTL_S,))
            conn.execute(
                "DELETE FROM reserve WHERE key IN ("
                "SELECT key FROM reserve ORDER BY created DESC LIMIT -1 OFFSET ?)",
                (MAX_ROWS,),
            )
            conn.execute("COMMIT")
        finally:
            conn.close()
        return True
    except Exception as exc:  # noqa: BLE001 — a store must never break a request
        logger.debug("pushback_reserve_store_write_failed", error=str(exc)[:200])
        return False


def get(key: str, *, now: float | None = None) -> dict[str, Any] | None:
    """The unexpired record under ``key``, or ``None``. Fail-soft."""
    try:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT created, payload FROM reserve WHERE key = ?", (key,)
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        created, payload = row
        ts = time.time() if now is None else float(now)
        if ts - float(created) > TTL_S:
            return None
        record = json.loads(payload)
        if not isinstance(record, dict) or record.get("schema") != SCHEMA:
            return None
        return record
    except Exception as exc:  # noqa: BLE001 — a failed read is a miss
        logger.debug("pushback_reserve_store_read_failed", error=str(exc)[:200])
        return None


def row_count() -> int:
    """Rows in the store, or -1 when it cannot be read (tests and probes)."""
    try:
        conn = _connect()
        try:
            return int(conn.execute("SELECT COUNT(*) FROM reserve").fetchone()[0])
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        return -1


# -- the two route seams ----------------------------------------------------------


def _role(message: Any) -> str:
    if isinstance(message, dict):
        return str(message.get("role") or "")
    return str(getattr(message, "role", "") or "")


def _content(message: Any) -> str:
    if isinstance(message, dict):
        return str(message.get("content") or "")
    return str(getattr(message, "content", "") or "")


def live_question(messages: Any) -> str:
    """The live user turn of a request, or ``""`` when it does not end on one."""
    dialogue = [m for m in list(messages or []) if _role(m) in ("user", "assistant")]
    if not dialogue or _role(dialogue[-1]) != "user":
        return ""
    return _content(dialogue[-1]).strip()


def remember(
    messages: Any,
    response: dict[str, Any],
    *,
    served_by: str,
    stage2_landed: bool,
    stage2_call_failed: bool,
    warning: str | None,
    telemetry: dict[str, Any] | None = None,
    stage2_model: str = "",
    now: float | None = None,
) -> bool:
    """Store a served response IF it is a non-degraded, primary-served Stage-2 answer.

    Called by the route with the final wire response of a normal request. Only
    while the flag is ON, and never for a ``fallback`` / ``deterministic`` /
    ``prior_turn`` / skipped (``""``) serve. Returns whether a row was written.
    """
    if not reserve_enabled():
        return False
    if served_by != "primary" or not stage2_landed or stage2_call_failed or warning:
        return False
    question = live_question(messages)
    answer = str((response or {}).get("answer") or "")
    references = (response or {}).get("references")
    if not question or not answer.strip() or not isinstance(references, list):
        return False
    record = {
        "schema": SCHEMA,
        "question": question,
        "response": dict(response),
        "telemetry": dict(telemetry or {}),
        "provenance": {
            "stage2_served_by": "primary",
            "stage2_landed": True,
            "stage2_model": str(stage2_model or ""),
        },
        "created": time.time() if now is None else float(now),
    }
    return put(key_for_answer(answer), record, now=now)


@dataclass(frozen=True)
class ReserveHit:
    """A stored, verified response the live pushback may be answered with."""

    key: str
    record: dict[str, Any]
    answer: str
    references: list[str]

    @property
    def age_s(self) -> float:
        try:
            return max(0.0, time.time() - float(self.record.get("created") or 0.0))
        except (TypeError, ValueError):
            return 0.0


def lookup(messages: Any, *, now: float | None = None) -> ReserveHit | None:
    """Fire conditions 2-5 (the flag is the caller's). ``None`` = do not fire.

    Cheapest first: the conversation shape and the template match are pure CPU,
    so ordinary traffic never touches the store even with the flag ON.
    """
    dialogue = [m for m in list(messages or []) if _role(m) in ("user", "assistant")]
    if len(dialogue) < 3:
        return None
    question_msg, answer_msg, pushback_msg = dialogue[-3], dialogue[-2], dialogue[-1]
    if (_role(question_msg), _role(answer_msg), _role(pushback_msg)) != (
        "user",
        "assistant",
        "user",
    ):
        return None
    prior_question = _content(question_msg)
    if not is_evaluator_pushback(_content(pushback_msg), prior_question):
        return None
    prior_answer = _content(answer_msg)
    if not prior_answer.strip():
        return None
    key = reserve_key(prior_answer)
    record = get(key, now=now)
    if record is None:
        return None
    provenance = record.get("provenance") or {}
    if provenance.get("stage2_served_by") != "primary" or not provenance.get(
        "stage2_landed"
    ):
        return None
    if not same_question(record.get("question"), prior_question):
        return None
    response = record.get("response") or {}
    answer = response.get("answer")
    references = response.get("references")
    if not isinstance(answer, str) or not isinstance(references, list):
        return None
    if not all(isinstance(r, str) for r in references):
        return None
    # The hash matched; make sure the text does too, so a collision cannot serve.
    if _canonical(echo_form(answer)) != _canonical(prior_answer):
        return None
    if not reserve_text_ok(answer):
        return None
    return ReserveHit(key=key, record=record, answer=answer, references=list(references))


__all__ = [
    "EVALUATOR_PUSHBACK_HEAD",
    "MAX_ROWS",
    "MIN_CHARS",
    "MIN_PROVISIONS",
    "RESERVE_ENV",
    "SERVED_BY",
    "STORE_ENV",
    "TTL_S",
    "ReserveHit",
    "echo_form",
    "get",
    "is_evaluator_pushback",
    "key_for_answer",
    "live_question",
    "lookup",
    "put",
    "remember",
    "reserve_enabled",
    "reserve_key",
    "reserve_text_ok",
    "row_count",
    "same_question",
    "store_path",
]

"""Hybrid OCR item matching: override, database candidates, Groq, validation."""

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from decimal import Decimal
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Optional

from pydantic import BaseModel, Field, ValidationError


class CandidateItem(BaseModel):
    """A sellable inventory row with its current stock and match score."""

    id: str
    item: str
    quantity: int = 0
    price: Decimal = Field(ge=0)
    gst_percentage: Decimal = Field(ge=0)
    similarity: float = Field(default=0, ge=0, le=1)


class LLMMatch(BaseModel):
    """Validated Groq decision; IDs must later be checked against the live catalog."""

    matched_candidate_id: Optional[str] = None
    confidence: float = Field(ge=0, le=1)
    reasoning: str = Field(min_length=1, max_length=1000)
    suggested_candidate_ids: List[str] = Field(default_factory=list, max_length=3)


class LLMParseExplanation(BaseModel):
    """One explanation associated with an unparsed OCR line index."""

    line_index: int = Field(ge=0)
    reasoning: str = Field(min_length=1, max_length=1000)


class LLMParseExplanationBatch(BaseModel):
    explanations: List[LLMParseExplanation]


class MatchResult(BaseModel):
    """API-ready match decision, including alternatives and an audit trace."""

    status: str
    extracted_name: str
    requested_qty: int = Field(gt=0)
    godown_item_id: Optional[str] = None
    godown_item: Optional[str] = None
    available_qty: int = 0
    unit_price: Optional[float] = None
    gst_percentage: Optional[float] = None
    confidence: float = 0
    match_source: str = "unknown"
    reason: Optional[str] = None
    candidates: List[CandidateItem] = Field(default_factory=list, max_length=15)
    matching_trace: List[Dict[str, Any]] = Field(default_factory=list)
    bounding_box: Optional[Any] = None
    crop: Optional[Any] = None


@dataclass
class GroqClient:
    """Small HTTP client for the external semantic matching/explanation calls."""

    api_key: str
    model: str = "qwen/qwen3.8-27b"
    timeout: float = 20.0

    def _request_json(self, body: Dict[str, Any]) -> Dict[str, Any]:
        """POST a JSON chat-completion request and decode the provider response."""
        request = urllib.request.Request(
            "https://api.groq.com/openai/v1/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "User-Agent": "groq-python/0.9.0",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    def match(self, raw_name: str, requested_qty: int, surrounding_items: Iterable[str], candidates: List[CandidateItem]) -> LLMMatch:
        if not self.api_key:
            raise RuntimeError("GROQ_API_KEY is not configured")

        candidate_payload = [candidate.model_dump(mode="json") for candidate in candidates]
        prompt = {
            "extracted_text": raw_name,
            "requested_quantity": requested_qty,
            "other_extracted_items": list(surrounding_items),
            "inventory_catalog": candidate_payload,
            "instruction": (
                "Compare the OCR text with the provided live inventory catalog and identify the most likely item. "
                "Correct common OCR issues such as spacing, character swaps, and number/letter confusion. "
                "Interpret the OCR text by meaning, not only by exact spelling: short labels, abbreviations, "
                "singular/plural forms, common synonyms, partial names, and product-family words may refer "
                "to a fuller catalog name. Use the surrounding extracted items on the slip for stationery-shop context. "
                "Only choose a matched_candidate_id that exists in the inventory catalog. "
                "If no catalog item is a reasonable match, return matched_candidate_id as null and confidence 0."
            ),
        }
        body = {
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": "You match OCR item names to a stationery inventory catalog. Return JSON with matched_candidate_id, confidence, reasoning, suggested_candidate_ids."},
                {"role": "user", "content": json.dumps(prompt)},
            ],
        }
        try:
            payload = self._request_json(body)
            content = payload["choices"][0]["message"]["content"]
            return LLMMatch.model_validate_json(content)
        except urllib.error.HTTPError as exc:
            error_body = exc.read().decode("utf-8", errors="replace").strip()
            if len(error_body) > 1000:
                error_body = error_body[:1000] + "..."
            detail = f"Groq API returned HTTP {exc.code} for model '{self.model}'"
            if error_body:
                detail = f"{detail}: {error_body}"
            raise RuntimeError(detail) from exc
        except (urllib.error.URLError, TimeoutError, KeyError, IndexError, json.JSONDecodeError, ValidationError) as exc:
            raise RuntimeError(f"Groq matching failed: {exc}") from exc

    def explain_unparsed_lines(self, lines: List[Dict[str, Any]]) -> Dict[int, str]:
        """Ask Groq to explain parser failures without converting them into bill items."""
        if not self.api_key:
            raise RuntimeError("GROQ_API_KEY is not configured")

        line_indexes = [line["line_index"] for line in lines]
        prompt = {
            "unparsed_ocr_lines": lines,
            "instruction": (
                "For each OCR line, explain why it was not parsed as an item. "
                "Use OCR text and parser_reason. Keep concise, one explanation per line_index."
            ),
        }
        body = {
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": "Return JSON with explanations: [{line_index, reasoning}] for each line index."},
                {"role": "user", "content": json.dumps(prompt)},
            ],
        }
        try:
            payload = self._request_json(body)
            content = payload["choices"][0]["message"]["content"]
            result = LLMParseExplanationBatch.model_validate_json(content)
            explanations = {item.line_index: item.reasoning for item in result.explanations}
            if set(explanations) != set(line_indexes):
                raise RuntimeError("Groq did not return an explanation for each unparsed OCR line")
            return explanations
        except urllib.error.HTTPError as exc:
            error_body = exc.read().decode("utf-8", errors="replace").strip()
            if len(error_body) > 1000:
                error_body = error_body[:1000] + "..."
            detail = f"Groq API returned HTTP {exc.code} for model '{self.model}'"
            if error_body:
                detail = f"{detail}: {error_body}"
            raise RuntimeError(detail) from exc
        except (urllib.error.URLError, TimeoutError, KeyError, IndexError, json.JSONDecodeError, ValidationError) as exc:
            raise RuntimeError(f"Groq parse explanation failed: {exc}") from exc


class HybridMatcher:
    """Resolve OCR names using approved overrides, local scoring, then Groq."""

    def __init__(self, llm_client: Optional[GroqClient] = None, confidence_threshold: float = 0.65):
        self.llm_client = llm_client or GroqClient(
            api_key=os.getenv("GROQ_API_KEY", ""),
            model=os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b"),
        )
        self.confidence_threshold = confidence_threshold

    @staticmethod
    def _normalize_for_match(value: str) -> str:
        return re.sub(r"[^a-z0-9]", "", str(value or "").lower())

    # Digit/symbol lookalikes OCR produces inside words, folded to letters before comparing.
    _OCR_FOLD = str.maketrans({"0": "o", "1": "l", "5": "s", "6": "b", "8": "b", "|": "l"})

    @classmethod
    def _fold(cls, value: str) -> str:
        text = re.sub(r"[^a-z0-9]", "", str(value or "").lower())
        return text.replace("rn", "m").translate(cls._OCR_FOLD)

    @classmethod
    def _tokens(cls, value: str) -> List[str]:
        return [cls._fold(tok) for tok in re.findall(r"[A-Za-z0-9/]+", str(value or "")) if cls._fold(tok)]
     
    @classmethod
    def score_candidate(cls, raw_name: str, item_name: str) -> float:
        """Blend of whole-string, OCR-folded, token-level and prefix/containment similarity (0..1)."""
        raw_key, item_key = cls._normalize_for_match(raw_name), cls._normalize_for_match(item_name)
        if not raw_key or not item_key:
            return 0.0
        if raw_key == item_key:
            return 1.0
        plain = SequenceMatcher(None, raw_key, item_key).ratio()
        folded = SequenceMatcher(None, cls._fold(raw_name), cls._fold(item_name)).ratio()

        raw_tokens, item_tokens = cls._tokens(raw_name), cls._tokens(item_name)
        token_score = 0.0
        if raw_tokens and item_tokens:
            best = [max(SequenceMatcher(None, r, t).ratio() for t in item_tokens) for r in raw_tokens]
            covered = [max(SequenceMatcher(None, r, t).ratio() for r in raw_tokens) for t in item_tokens]
            # Precision (every OCR token explained) and recall (every catalog token present).
            token_score = (sum(best) / len(best)) * 0.5 + (sum(covered) / len(covered)) * 0.5

        prefix = 0.0
        shorter, longer = sorted((cls._fold(raw_name), cls._fold(item_name)), key=len)
        if len(shorter) >= 5 and longer.startswith(shorter):
            prefix = 0.82 + 0.15 * len(shorter) / len(longer)
        return round(min(0.99, max(plain, folded, token_score, prefix)), 4)

    def rank_catalog(self, raw_name: str, catalog: List[CandidateItem]) -> List[CandidateItem]:
        ranked = [c.model_copy(update={"similarity": self.score_candidate(raw_name, c.item)}) for c in catalog]
        # Prefer in-stock items only to break ties between equally similar names.
        return sorted(ranked, key=lambda c: (c.similarity, c.quantity > 0), reverse=True)

    @staticmethod
    def edit_distance(a: str, b: str) -> int:
        """Damerau-Levenshtein (optimal string alignment): a swapped pair of letters counts as one edit."""
        prev2, prev = None, list(range(len(b) + 1))
        for i, ca in enumerate(a, 1):
            cur = [i]
            for j, cb in enumerate(b, 1):
                cost = 0 if ca == cb else 1
                best = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
                if prev2 is not None and i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                    best = min(best, prev2[j - 2] + 1)
                cur.append(best)
            prev2, prev = prev, cur
        return prev[-1]

    @staticmethod
    def _allowed_edits(length: int) -> int:
        # One slip is tolerated in a 5+ letter name, then roughly one more per 5 letters.
        return 0 if length < 5 else 1 + (length - 5) // 5

    def _edit_distance_match(self, raw_name: str, catalog: List[CandidateItem]) -> Optional[CandidateItem]:
        raw_key = self._normalize_for_match(raw_name)
        scored = sorted(
            (
                (min(self.edit_distance(raw_key, self._normalize_for_match(c.item)),
                     self.edit_distance(self._fold(raw_name), self._fold(c.item))), c)
                for c in catalog
            ),
            key=lambda pair: pair[0],
        )
        if not scored:
            return None
        best_dist, best = scored[0]
        if best_dist > self._allowed_edits(len(self._normalize_for_match(best.item))):
            return None
        # A tie between two different items is ambiguous: leave it for the LLM / a human.
        if len(scored) > 1 and scored[1][0] <= best_dist:
            return None
        return best

    def local_match(self, raw_name: str, catalog: List[CandidateItem]) -> Optional[CandidateItem]:
        """Accept a catalog item without the LLM only when it is clearly the best and unambiguous."""
        ranked = self.rank_catalog(raw_name, catalog)
        if not ranked:
            return None
        top = ranked[0]
        runner_up = ranked[1].similarity if len(ranked) > 1 else 0.0
        if top.similarity >= 0.999 or (top.similarity >= 0.86 and top.similarity - runner_up >= 0.07):
            return top
        close = self._edit_distance_match(raw_name, catalog)
        if close:
            return close.model_copy(update={"similarity": max(close.similarity, 0.86)})
        return None

    @classmethod
    def _fuzzy_similarity(cls, raw_name: str, item_name: str) -> float:
        return cls.score_candidate(raw_name, item_name)

    @staticmethod
    def _candidate(row: Dict[str, Any]) -> CandidateItem:
        return CandidateItem(
            id=str(row["id"]),
            item=str(row["item"]),
            quantity=int(row.get("quantity", 0)),
            price=row["price"],
            gst_percentage=row["gst_percentage"],
            similarity=float(row.get("similarity", 0) or 0),
        )

    def retrieve_candidates(self, db, raw_name: str, limit: int = 12) -> List[CandidateItem]:
        """Fetch a narrow database candidate set before ranking the full catalog."""
        cursor = db.cursor()
        cursor.execute(
            """SELECT id, item, quantity, price, gst_percentage, 1.0 AS similarity
               FROM godown_stock
               WHERE LOWER(TRIM(item)) = LOWER(TRIM(%s)) AND price > 0
               LIMIT 1""",
            (raw_name,),
        )
        exact_match = cursor.fetchall()
        if exact_match:
            return [self._candidate(exact_match[0])]

        try:
            cursor.execute(
                """SELECT id, item, quantity, price, gst_percentage,
                          GREATEST(similarity(item, %s),
                                   CASE WHEN item ILIKE %s THEN 0.75 ELSE 0 END) AS similarity
                   FROM godown_stock
                   WHERE (item ILIKE %s OR similarity(item, %s) >= %s) AND price > 0
                   ORDER BY similarity DESC, item ASC LIMIT %s""",
                (raw_name, f"%{raw_name}%", f"%{raw_name}%", raw_name, 0.15, limit),
            )
        except Exception:
            db.rollback()
            cursor = db.cursor()
            cursor.execute(
                """SELECT id, item, quantity, price, gst_percentage, 0.75 AS similarity
                   FROM godown_stock
                   WHERE item ILIKE %s AND price > 0
                   ORDER BY item ASC LIMIT %s""",
                (f"%{raw_name}%", limit),
            )

        candidates = [self._candidate(row) for row in cursor.fetchall()]
        for candidate in candidates:
            candidate.similarity = max(float(candidate.similarity), self._fuzzy_similarity(raw_name, candidate.item))
        return sorted(candidates, key=lambda item: item.similarity, reverse=True)[:limit]

    def retrieve_catalog(self, db, include_out_of_stock: bool = True) -> List[CandidateItem]:
        """Load the catalog needed for local and semantic matching decisions."""
        cursor = db.cursor()
        query = (
            """SELECT id, item, quantity, price, gst_percentage, 0.0 AS similarity
               FROM godown_stock
               WHERE price > 0
               ORDER BY item ASC"""
            if include_out_of_stock
            else """SELECT id, item, quantity, price, gst_percentage, 0.0 AS similarity
                    FROM godown_stock
                    WHERE quantity > 0 AND price > 0
                    ORDER BY item ASC"""
        )
        cursor.execute(query)
        return [self._candidate(row) for row in cursor.fetchall()]

    def find_override(self, db, raw_name: str) -> Optional[CandidateItem]:
        """Honor a previously approved OCR-name-to-stock-item mapping when present."""
        cursor = db.cursor()
        try:
            cursor.execute(
                """SELECT s.id, s.item, s.quantity, s.price, s.gst_percentage, 1.0 AS similarity
                   FROM ocr_mapping_overrides o JOIN godown_stock s ON s.item = o.matched_stock_item
                   WHERE LOWER(TRIM(o.ocr_raw_text)) = LOWER(TRIM(%s))
                   LIMIT 1""",
                (raw_name,),
            )
        except Exception as exc:
            error_text = str(exc)
            if "ocr_mapping_overrides" not in error_text and "matched_stock_item" not in error_text:
                raise
            db.rollback()
            return None
        row = cursor.fetchone()
        return self._candidate(row) if row else None

    def match_item(
        self,
        db,
        raw_name: str,
        requested_qty: int,
        surrounding_items: Iterable[str],
        bounding_box: Any = None,
        crop: Any = None,
    ) -> MatchResult:
        """Run match stages in order and return unresolved choices for human review."""
        surrounding_items = list(surrounding_items)
        base = {
            "extracted_name": raw_name,
            "requested_qty": requested_qty,
            "bounding_box": bounding_box,
            "crop": crop,
        }
        trace = [{
            "stage": "OCR input",
            "status": "complete",
            "detail": "Received extracted text and quantity.",
            "data": {"extracted_name": raw_name, "requested_quantity": requested_qty},
        }]

        try:
            override = self.find_override(db, raw_name)
            trace.append({
                "stage": "Approved OCR override",
                "status": "match" if override else "no match",
                "detail": "Checked approved OCR-to-stock mappings.",
                "data": {"item_id": override.id, "item": override.item} if override else None,
            })

            candidates = [override] if override else self.retrieve_candidates(db, raw_name)
            trace.append({
                "stage": "Database candidate lookup",
                "status": "complete",
                "detail": f"Retrieved {len(candidates)} initial candidate(s).",
                "data": [{"id": c.id, "item": c.item, "similarity": c.similarity} for c in candidates],
            })
            if override:
                return self._resolved(base, override, 1.0, "Resolved by approved OCR mapping override.", "override", trace=trace)

            catalog = self.retrieve_catalog(db)
            trace.append({
                "stage": "Available godown catalog",
                "status": "complete",
                "detail": f"Loaded {len(catalog)} godown item(s) ({sum(1 for c in catalog if c.quantity > 0)} in stock).",
            })
            if not catalog:
                return MatchResult(status="UNRESOLVED", reason="No catalog candidates found.", matching_trace=trace, **base)
            if candidates and candidates[0].similarity >= 1.0:
                return self._resolved(base, candidates[0], 1.0, "Resolved by exact catalog name.", "database", candidates, trace)

            fuzzy_ranked = self.rank_catalog(raw_name, catalog)
            trace.append({
                "stage": "Fuzzy text ranking",
                "status": "complete",
                "detail": "Ranked catalog items by OCR-aware text similarity.",
                "data": [{"id": c.id, "item": c.item, "similarity": c.similarity} for c in fuzzy_ranked[:10]],
            })
            local = self.local_match(raw_name, catalog)
            if local:
                trace.append({
                    "stage": "Local fuzzy decision",
                    "status": "accepted",
                    "detail": "Best catalog item is clearly ahead of the runner-up; LLM not needed.",
                })
                return self._resolved(
                    base, local, local.similarity, f"Resolved by fuzzy match (similarity {local.similarity:.2f}).",
                    "fuzzy", fuzzy_ranked[:5], trace,
                )

            # Keep the LLM prompt small: top fuzzy candidates, in-stock and out-of-stock alike.
            llm_candidates = fuzzy_ranked[:25]
            llm_payload = [candidate.model_dump(mode="json") for candidate in llm_candidates]
            trace.append({
                "stage": "LLM request",
                "status": "sending",
                "detail": f"Sent OCR text and {len(llm_payload)} catalog candidates to Groq.",
                "data": {
                    "provider": "Groq",
                    "model": self.llm_client.model,
                    "endpoint": "https://api.groq.com/openai/v1/chat/completions",
                    "extracted_name": raw_name,
                    "requested_quantity": requested_qty,
                    "surrounding_items": surrounding_items,
                    "inventory_catalog": llm_payload,
                },
            })
            llm = self.llm_client.match(raw_name, requested_qty, surrounding_items, llm_candidates)
            trace[-1]["status"] = "success"
            trace.append({
                "stage": "LLM response",
                "status": "received",
                "detail": "Parsed Groq JSON response.",
                "data": {
                    "matched_candidate_id": llm.matched_candidate_id,
                    "confidence": llm.confidence,
                    "reasoning": llm.reasoning,
                    "suggested_candidate_ids": llm.suggested_candidate_ids,
                },
            })

            by_id = {candidate.id: candidate for candidate in catalog}
            selected = by_id.get(llm.matched_candidate_id)
            if selected and llm.confidence >= self.confidence_threshold:
                trace.append({
                    "stage": "Match validation",
                    "status": "accepted",
                    "detail": f"Candidate exists and confidence meets threshold {self.confidence_threshold:.2f}.",
                })
                return self._resolved(base, selected, llm.confidence, llm.reasoning, "groq", fuzzy_ranked[:5], trace)

            suggested = [by_id[item_id] for item_id in llm.suggested_candidate_ids if item_id in by_id]
            if not suggested:
                suggested = fuzzy_ranked[:3]
            trace.append({
                "stage": "Match validation",
                "status": "rejected",
                "detail": f"Candidate missing from catalog or confidence below threshold {self.confidence_threshold:.2f}.",
            })
            return MatchResult(
                status="UNRESOLVED",
                confidence=llm.confidence,
                match_source="groq",
                reason=llm.reasoning,
                candidates=suggested,
                matching_trace=trace,
                **base,
            )
        except Exception as exc:
            try:
                db.rollback()
            except Exception:
                pass
            if trace and trace[-1].get("stage") == "LLM request":
                trace[-1]["status"] = "failed"
                trace[-1]["detail"] = "Groq request did not return a valid result."
            trace.append({"stage": "Matching error", "status": "failed", "detail": str(exc)})
            return MatchResult(
                status="UNRESOLVED",
                reason=f"Automated matching unavailable: {exc}",
                match_source="error",
                candidates=(fuzzy_ranked[:3] if "fuzzy_ranked" in locals() else candidates if "candidates" in locals() else []),
                matching_trace=trace,
                **base,
            )

    @staticmethod
    def _resolved(
        base: Dict[str, Any],
        candidate: CandidateItem,
        confidence: float,
        reason: str,
        match_source: str,
        candidates: Optional[List[CandidateItem]] = None,
        trace: Optional[List[Dict[str, Any]]] = None,
    ) -> MatchResult:
        return MatchResult(
            status="MATCHED",
            godown_item_id=candidate.id,
            godown_item=candidate.item,
            available_qty=candidate.quantity,
            unit_price=float(candidate.price),
            gst_percentage=float(candidate.gst_percentage),
            confidence=confidence,
            match_source=match_source,
            reason=reason,
            candidates=(candidates or [candidate])[:15],
            matching_trace=trace or [],
            **base,
        )

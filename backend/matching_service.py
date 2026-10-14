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
    id: str
    item: str
    quantity: int = 0
    price: Decimal = Field(ge=0)
    gst_percentage: Decimal = Field(ge=0)
    similarity: float = Field(default=0, ge=0, le=1)


class LLMMatch(BaseModel):
    matched_candidate_id: Optional[str] = None
    confidence: float = Field(ge=0, le=1)
    reasoning: str = Field(min_length=1, max_length=1000)
    suggested_candidate_ids: List[str] = Field(default_factory=list, max_length=3)


class MatchResult(BaseModel):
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
    api_key: str
    model: str = "qwen/qwen3.8-27b"
    timeout: float = 20.0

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
                "to a fuller catalog name. Do not treat a meaningful partial or alternate product name as "
                "unrelated merely because the catalog uses a different spelling or a more specific name. "
                "Each catalog item's similarity is its fuzzy text score against the OCR text. Use it to rank "
                "plausible candidates, but prefer a stronger meaning or intent match over a higher spelling score. "
                "Use the surrounding extracted items on the slip for context, but only choose an id that exists in the inventory catalog. "
                "If the OCR text is a likely misread of a product name in the catalog, choose that catalog item even when the raw text is not exact. "
                "Return confidence from 0 to 1. If no catalog item is a reasonable match, use null and confidence 0."
            ),
        }
        body = json.dumps({
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": "You match OCR item names to the supplied live inventory catalog. Return JSON with matched_candidate_id, confidence, reasoning, suggested_candidate_ids."},
                {"role": "user", "content": json.dumps(prompt)},
            ],
        }).encode("utf-8")
        request = urllib.request.Request(
            "https://api.groq.com/openai/v1/chat/completions",
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "User-Agent": "groq-python/0.9.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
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


class HybridMatcher:
    def __init__(self, llm_client: Optional[GroqClient] = None, confidence_threshold: float = 0.65):
        self.llm_client = llm_client or GroqClient(
            api_key=os.getenv("GROQ_API_KEY", ""),
            model=os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b"),
        )
        self.confidence_threshold = confidence_threshold

    @staticmethod
    def _normalize_for_match(value: str) -> str:
        return re.sub(r"[^a-z0-9]", "", str(value or "").lower())

    @classmethod
    def _fuzzy_similarity(cls, raw_name: str, item_name: str) -> float:
        raw_key = cls._normalize_for_match(raw_name)
        candidate_key = cls._normalize_for_match(item_name)

        if not raw_key or not candidate_key:
            return 0.0
        if raw_key == candidate_key:
            return 1.0

        base_score = SequenceMatcher(None, raw_key, candidate_key).ratio()
        return round(max(0.0, min(1.0, base_score)), 4)

    @staticmethod
    def _candidate(row: Dict[str, Any]) -> CandidateItem:
        return CandidateItem(
            id=str(row["id"]), item=str(row["item"]), quantity=int(row.get("quantity", 0)),  
            price=row["price"], gst_percentage=row["gst_percentage"],
            similarity=float(row.get("similarity", 0) or 0),
        )

    def retrieve_candidates(self, db, raw_name: str, limit: int = 12) -> List[CandidateItem]:
        cursor = db.cursor()
        cursor.execute(
            """SELECT id, item, quantity, price, gst_percentage, 1.0 AS similarity
               FROM godown_stock
               WHERE LOWER(TRIM(item)) = LOWER(TRIM(%s))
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
                   WHERE item ILIKE %s OR similarity(item, %s) >= %s
                   ORDER BY similarity DESC, item ASC LIMIT %s""",
                (raw_name, f"%{raw_name}%", f"%{raw_name}%", raw_name, 0.15, limit),
            )
        except Exception:
            # Keep exact and substring matching available when pg_trgm is not installed.
            db.rollback()
            cursor = db.cursor()
            cursor.execute(
                """SELECT id, item, quantity, price, gst_percentage, 0.75 AS similarity
                   FROM godown_stock
                   WHERE item ILIKE %s
                   ORDER BY item ASC LIMIT %s""",
                (f"%{raw_name}%", limit),
            )

        candidates = [self._candidate(row) for row in cursor.fetchall()]
        for candidate in candidates:
            candidate.similarity = max(
                float(candidate.similarity),
                self._fuzzy_similarity(raw_name, candidate.item),
            )
        return sorted(candidates, key=lambda item: item.similarity, reverse=True)[:limit]

    def retrieve_catalog(self, db) -> List[CandidateItem]:
        cursor = db.cursor()
        cursor.execute(
            """SELECT id, item, quantity, price, gst_percentage, 0.0 AS similarity
               FROM godown_stock
               WHERE quantity > 0
               ORDER BY item ASC"""
        )
        return [self._candidate(row) for row in cursor.fetchall()]

    def find_override(self, db, raw_name: str) -> Optional[CandidateItem]:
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
            # The override table is an optional optimization. A missing migration
            # must not prevent normal catalog matching from running.
            error_text = str(exc)
            if "ocr_mapping_overrides" not in error_text and "matched_stock_item" not in error_text:
                raise
            db.rollback()
            return None
        row = cursor.fetchone()
        return self._candidate(row) if row else None

    def match_item(self, db, raw_name: str, requested_qty: int, surrounding_items: Iterable[str],
                   bounding_box: Any = None, crop: Any = None) -> MatchResult:
        surrounding_items = list(surrounding_items)
        base = {"extracted_name": raw_name, "requested_qty": requested_qty,
                "bounding_box": bounding_box, "crop": crop}
        trace = [{
            "stage": "OCR input",
            "status": "complete",
            "detail": "Received the extracted item name and requested quantity.",
            "data": {"extracted_name": raw_name, "requested_quantity": requested_qty},
        }]
        try:
            override = self.find_override(db, raw_name)
            trace.append({
                "stage": "Approved OCR override",
                "status": "match" if override else "no match",
                "detail": "Checked approved OCR text-to-stock mappings.",
                "data": ({"item_id": override.id, "item": override.item} if override else None),
            })
            candidates = [override] if override else self.retrieve_candidates(db, raw_name)
            trace.append({
                "stage": "Database candidate lookup",
                "status": "complete",
                "detail": f"Retrieved {len(candidates)} exact, substring, or PostgreSQL-similarity candidate(s).",
                "data": [
                    {"id": candidate.id, "item": candidate.item, "similarity": candidate.similarity}
                    for candidate in candidates
                ],
            })
            if override:
                return self._resolved(base, override, 1.0, "Resolved by approved OCR mapping override.",
                                      "override", trace=trace)
            catalog = self.retrieve_catalog(db)
            trace.append({
                "stage": "Available godown catalog",
                "status": "complete",
                "detail": f"Loaded {len(catalog)} catalog item(s) with stock greater than zero.",
            })
            if not catalog:
                return MatchResult(status="UNRESOLVED", reason="No catalog candidates found.",
                                   matching_trace=trace, **base)
            if candidates and candidates[0].similarity >= 1.0:
                return self._resolved(base, candidates[0], 1.0, "Resolved by exact catalog name.",
                                      "database", candidates, trace)

            fuzzy_ranked = sorted(catalog, key=lambda candidate: self._fuzzy_similarity(raw_name, candidate.item), reverse=True)
            for candidate in fuzzy_ranked:
                candidate.similarity = self._fuzzy_similarity(raw_name, candidate.item)
            candidates = fuzzy_ranked
            llm_payload = [candidate.model_dump(mode="json") for candidate in fuzzy_ranked]
            trace.append({
                "stage": "Fuzzy text ranking",
                "status": "complete",
                "detail": "Normalized the OCR and catalog text to lowercase letters and digits, then ranked with difflib.SequenceMatcher. This score ranks candidates; it does not decide the match.",
                "data": [
                    {"id": candidate.id, "item": candidate.item, "similarity": candidate.similarity}
                    for candidate in fuzzy_ranked
                ],
            })
            trace.append({
                "stage": "LLM request",
                "status": "sending",
                "detail": f"Sending the OCR item, quantity, surrounding OCR item names, and {len(llm_payload)} available-stock candidate(s) to Groq.",
                "data": {
                    "provider": "Groq",
                    "model": self.llm_client.model,
                    "endpoint": "https://api.groq.com/openai/v1/chat/completions",
                    "extracted_name": raw_name,
                    "requested_quantity": requested_qty,
                    "surrounding_items": list(surrounding_items),
                    "inventory_catalog": llm_payload,
                },
            })
            llm = self.llm_client.match(raw_name, requested_qty, surrounding_items, fuzzy_ranked)
            trace[-1]["status"] = "success"
            trace.append({
                "stage": "LLM response",
                "status": "received",
                "detail": "Parsed the LLM JSON response.",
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
                    "detail": f"The returned candidate exists in the available catalog and confidence meets the {self.confidence_threshold:.2f} threshold.",
                })
                return self._resolved(base, selected, llm.confidence, llm.reasoning,
                                      "groq", fuzzy_ranked[:5], trace)

            suggested = [by_id[item_id] for item_id in llm.suggested_candidate_ids if item_id in by_id]
            if not suggested:
                suggested = fuzzy_ranked[:3]
            trace.append({
                "stage": "Match validation",
                "status": "rejected",
                "detail": f"The returned item was missing from the available catalog or confidence was below the {self.confidence_threshold:.2f} threshold.",
            })
            return MatchResult(status="UNRESOLVED", confidence=llm.confidence,
                               match_source="groq", reason=llm.reasoning, candidates=suggested,
                               matching_trace=trace, **base)
        except Exception as exc:
            try:
                db.rollback()
            except Exception:
                pass
            if trace[-1].get("stage") == "LLM request":
                trace[-1]["status"] = "failed"
                trace[-1]["detail"] = "Groq request did not return a valid match result."
            trace.append({
                "stage": "Matching error",
                "status": "failed",
                "detail": str(exc),
            })
            return MatchResult(status="UNRESOLVED", reason=f"Automated matching unavailable: {exc}",
                               match_source="error",
                               candidates=(candidates if "candidates" in locals() else []),
                               matching_trace=trace, **base)

    @staticmethod
    def _resolved(base, candidate: CandidateItem, confidence: float, reason: str, match_source: str,
                  candidates: Optional[List[CandidateItem]] = None,
                  trace: Optional[List[Dict[str, Any]]] = None) -> MatchResult:
        return MatchResult(status="MATCHED", godown_item_id=candidate.id, godown_item=candidate.item,
                           available_qty=candidate.quantity, unit_price=float(candidate.price),
                           gst_percentage=float(candidate.gst_percentage), confidence=confidence,
                           match_source=match_source,
                           reason=reason, candidates=(candidates or [candidate])[:15],
                           matching_trace=trace or [], **base)
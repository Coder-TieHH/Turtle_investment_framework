"""Versioned request and domain schemas for the Turtle Agent."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


SCHEMA_VERSION = "1.0"


class Market(str, Enum):
    CN = "CN"
    HK = "HK"
    US = "US"


class RunStatus(str, Enum):
    DRAFT = "draft"
    AWAITING_EVIDENCE = "awaiting_evidence"
    EXTRACTING = "extracting"
    READY_FOR_REVIEW = "ready_for_review"
    BLOCKED = "blocked"
    FINALIZED = "finalized"
    FAILED = "failed"


class GateStatus(str, Enum):
    BLOCKED = "blocked"
    REVIEW_REQUIRED = "review_required"
    READY = "ready"


class ReviewDecision(str, Enum):
    APPROVE = "approve"
    REJECT = "reject"
    WAIVE = "waive"


class SourceKind(str, Enum):
    FILING = "filing"
    REGULATOR = "regulator"
    COMPANY_IR = "company_ir"
    OFFICIAL_STATISTICS = "official_statistics"
    MARKET_DATA = "market_data"
    FALLBACK_MARKET_DATA = "fallback_market_data"
    USER_UPLOAD = "user_upload"
    SECONDARY_WEB = "secondary_web"


class AnalysisCreate(BaseModel):
    schema_version: Literal[SCHEMA_VERSION] = SCHEMA_VERSION
    stock_code: str = Field(min_length=1, max_length=16)
    holding_channel: Optional[str] = Field(default=None, max_length=60)
    prompt: Optional[str] = Field(default=None, max_length=800)

    @field_validator("stock_code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return value.strip().upper()


class AnalysisSummary(BaseModel):
    id: UUID
    stock_code: str
    market: Market
    status: RunStatus
    gate_status: GateStatus
    created_at: datetime
    updated_at: datetime


class SourceCreate(BaseModel):
    schema_version: Literal[SCHEMA_VERSION] = SCHEMA_VERSION
    kind: SourceKind
    url: Optional[str] = None
    title: Optional[str] = Field(default=None, max_length=240)
    captured_at: Optional[datetime] = None


class FactCreate(BaseModel):
    schema_version: Literal[SCHEMA_VERSION] = SCHEMA_VERSION
    name: str = Field(min_length=1, max_length=160)
    value: str = Field(min_length=1, max_length=500)
    value_type: Literal["text", "number", "percentage", "date", "currency"] = "text"
    source_id: UUID
    evidence_id: UUID
    quote: str = Field(min_length=1, max_length=2000)
    confidence: Literal["high", "medium", "low"] = "medium"


class ClaimCreate(BaseModel):
    schema_version: Literal[SCHEMA_VERSION] = SCHEMA_VERSION
    text: str = Field(min_length=1, max_length=3000)
    claim_type: Literal["observation", "inference", "risk", "strategy_signal"]
    confidence: Literal["high", "medium", "low"]
    fact_ids: list[UUID] = Field(default_factory=list)
    evidence_ids: list[UUID] = Field(default_factory=list)
    calculation_ids: list[UUID] = Field(default_factory=list)


class ReviewCreate(BaseModel):
    schema_version: Literal[SCHEMA_VERSION] = SCHEMA_VERSION
    decision: ReviewDecision
    reason: str = Field(min_length=3, max_length=2000)


class CalculationCreate(BaseModel):
    schema_version: Literal[SCHEMA_VERSION] = SCHEMA_VERSION
    name: str = Field(min_length=1, max_length=160)
    formula: str = Field(min_length=1, max_length=1000)
    inputs: dict[str, Any]
    result: str = Field(min_length=1, max_length=500)
    unit: str = Field(default="", max_length=40)


class ProviderSettings(BaseModel):
    schema_version: Literal[SCHEMA_VERSION] = SCHEMA_VERSION
    provider: Literal["openai_compatible", "anthropic", "deepseek"] = "openai_compatible"
    api_base: Optional[str] = None
    api_key_env: str = Field(default="OPENAI_API_KEY", min_length=1, max_length=80)
    primary_model: str = Field(default="", max_length=120)
    verifier_model: str = Field(default="", max_length=120)


class ScreeningCreate(BaseModel):
    schema_version: Literal[SCHEMA_VERSION] = SCHEMA_VERSION
    tier1_only: bool = False
    tier2_limit: Optional[int] = Field(default=None, ge=1, le=500)
    min_roe: Optional[float] = None
    max_pe: Optional[float] = None
    min_gross_margin: Optional[float] = None

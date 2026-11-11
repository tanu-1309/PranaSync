"""Structured output of the medical AI workflows.

The model writes the `AssessmentDraft` fields only. The server adds the id and the model metadata, so a model can never invent them.
Every list that makes the output honest (uncertainty, limitations) must be non-empty: an answer with no stated uncertainty is rejected.
"""
from __future__ import annotations

import time
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# How soon the output says a person should look at this. There is deliberately no "all clear" value: missing information is never treated as normal.
Urgency = Literal["routine_discussion", "requires_clinical_review", "seek_urgent_care"]


class ClinicalReference(BaseModel):
    """A reference the portal itself supplied (never one the model made up)."""
    model_config = ConfigDict(extra="ignore")
    title: str
    source: str
    url: str | None = None
    published: str | None = None
    passage: str | None = None


class AssessmentDraft(BaseModel):
    """What the model is asked to write."""
    model_config = ConfigDict(extra="ignore")
    reported_symptoms: list[str] = Field(default_factory=list)
    analytical_findings: list[str] = Field(default_factory=list)
    medical_interpretations: list[str] = Field(default_factory=list)
    possible_explanations: list[str] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)
    contradicting_evidence: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    clinical_references: list[ClinicalReference] = Field(default_factory=list)
    recommended_next_steps: list[str] = Field(default_factory=list)
    urgency: Urgency = "requires_clinical_review"
    uncertainty: list[str]
    limitations: list[str]

    @field_validator("uncertainty", "limitations")
    @classmethod
    def _not_empty(cls, v: list[str]) -> list[str]:
        v = [s for s in v if isinstance(s, str) and s.strip()]
        if not v:
            raise ValueError("must state at least one item")
        return v

    @field_validator("*", mode="before")
    @classmethod
    def _strings_only(cls, v, info):
        # lists of text must really be lists of text (a model sometimes returns one string, or nested objects)
        if info.field_name in ("urgency", "clinical_references"):
            return v
        if isinstance(v, str):
            return [v]
        if isinstance(v, list) and not all(isinstance(x, str) for x in v):
            raise ValueError(f"{info.field_name} must be a list of text")
        return v


class ModelMetadata(BaseModel):
    provider: str
    model_name: str
    model_version: str
    timestamp: str = Field(default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%S"))
    inference_status: Literal["ok", "failed", "rejected"]
    latency_ms: int | None = None


class Assessment(AssessmentDraft):
    """The draft plus what only the server may add."""
    assessment_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    patient_context: dict = Field(default_factory=dict)
    model_metadata: ModelMetadata


class SafeError(BaseModel):
    """What the portal returns when there is no valid model output. It never contains a half-valid answer."""
    status: Literal["error"] = "error"
    kind: str
    message: str
    detail: str | None = None      # why a rejected answer failed the checks (for logs and the comparison view, never a patient sentence)
    model_metadata: ModelMetadata

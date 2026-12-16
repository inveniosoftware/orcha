# SPDX-FileCopyrightText: 2026 CERN.
# SPDX-License-Identifier: MIT

"""Database models for the Orcha workflow system."""

from datetime import UTC, datetime
from enum import Enum

from nanoid import generate
from sqlalchemy import JSON, Column, DateTime, UniqueConstraint
from sqlmodel import Field, SQLModel


def nanoid():
    """Generate a 21-character nanoid."""
    return generate("0123456789abcdefghijklmnopqrstuvwxyz", size=21)


class WorkflowStatus(str, Enum):
    """Status of a workflow execution."""

    PROCESSING = "processing"
    SUCCESS = "success"
    ERROR = "error"


class FeedbackRating(str, Enum):
    """User feedback rating for a workflow result field."""

    POSITIVE = "positive"
    NEGATIVE = "negative"


class Workflow(SQLModel, table=True):
    """Database model for a workflow execution."""

    id: int | None = Field(default=None, primary_key=True)
    public_id: str = Field(default_factory=nanoid, unique=True)
    workflow_type: str
    params: dict = Field(default_factory=dict, sa_column=Column(JSON))
    status: WorkflowStatus
    tenant_id: str
    user_id: str | None = None
    result: dict | None = Field(default=None, sa_column=Column(JSON))
    created: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    start_time: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    end_time: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )


class WorkflowFeedback(SQLModel, table=True):
    """Append-only feedback for a workflow result field."""

    __tablename__ = "workflow_feedback"

    id: int | None = Field(default=None, primary_key=True)
    workflow_id: int = Field(foreign_key="workflow.id")
    tenant_id: str
    user_id: str | None = None
    field_path: str
    rating: FeedbackRating
    comment: str | None = None
    created: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class SuggestionCache(SQLModel, table=True):
    """Cache of PDF text and resolved metadata suggestions, keyed by file checksum."""

    __tablename__ = "suggestion_cache"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "checksum",
            "extractor",
            "pages_key",
            name="uq_suggestion_cache_key",
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    tenant_id: str
    checksum: str
    extractor: str
    pages_key: str
    extraction_result: dict | None = Field(default=None, sa_column=Column(JSON))
    suggestions: dict | None = Field(default=None, sa_column=Column(JSON))
    source_workflow_id: str | None = None
    created: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    updated: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )

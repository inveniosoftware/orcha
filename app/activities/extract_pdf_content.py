# SPDX-FileCopyrightText: 2026 CERN.
# SPDX-License-Identifier: MIT

import logging
from datetime import UTC, datetime, timedelta

import httpx
from pydantic import BaseModel
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import select
from temporalio import activity
from temporalio.common import RetryPolicy
from temporalio.exceptions import ApplicationError

from app.activities.utils import http_verify
from app.database.models import SuggestionCache
from app.database.session import get_engine, get_session
from app.extractors import get_extractor
from app.extractors.errors import InvalidPageSelectionError
from app.workflows.specs import WorkflowContext

logger = logging.getLogger(__name__)

EXTRACT_PDF_TEXT_RETRY_POLICY = RetryPolicy(
    initial_interval=timedelta(seconds=1),
    backoff_coefficient=1.0,
    maximum_interval=timedelta(seconds=1),
    maximum_attempts=2,
)


class ExtractPdfContentRequest(BaseModel):
    """Request to extract PDF content from a URL."""

    url: str
    extractor: str = "pdfplumber"  # Default to pdfplumber
    pages: list[int] | None = None  # Optional list of page numbers (1-indexed)
    checksum: str | None = None


class ExtractPdfContentResponse(BaseModel):
    """Response containing extracted PDF text and page numbers."""

    text: str
    extractor: str
    pages_extracted: list[int]  # List of 1-indexed page numbers that were extracted


@activity.defn
async def extract_pdf_text(
    request: ExtractPdfContentRequest,
    context: WorkflowContext,
) -> ExtractPdfContentResponse:
    """Download PDF from a URL and extract its content using the specified extractor."""
    try:
        verify = http_verify(request.url)
    except ValueError as e:
        raise ApplicationError(
            str(e),
            type="HostNotAllowed",
            non_retryable=True,
        ) from e

    if request.checksum is not None:
        try:
            with get_session() as session:
                cached = session.exec(
                    select(SuggestionCache.extraction_result)
                    .where(SuggestionCache.checksum == request.checksum)
                    .where(SuggestionCache.tenant_id == context.tenant_id)
                    .where(SuggestionCache.extractor == request.extractor)
                    .where(SuggestionCache.pages_key == str(request.pages))
                ).one_or_none()
        except SQLAlchemyError:
            logger.exception("Error reading extraction cache")
            cached = None

        if cached is not None:
            return ExtractPdfContentResponse(
                text=cached["text"],
                pages_extracted=cached["pages_extracted"],
                extractor=request.extractor,
            )

    async with httpx.AsyncClient(verify=verify) as client:
        response = await client.get(request.url)
        response.raise_for_status()
        pdf_bytes = response.content

    # Extract content using the extraction module
    try:
        extractor = get_extractor(request.extractor)
    except ValueError as e:
        # Convert ValueError to non-retryable ApplicationError for proper
        # Temporal error handling
        raise ApplicationError(
            str(e),
            type="InvalidExtractor",
            non_retryable=True,
        ) from e

    try:
        result = extractor.extract(pdf_bytes, request.pages)
    except InvalidPageSelectionError as e:
        raise ApplicationError(
            str(e),
            type="InvalidPageSelection",
            non_retryable=True,
        ) from e

    if request.checksum is not None:
        try:
            with get_session() as session:
                insert_update = (
                    sqlite_insert
                    if get_engine().dialect.name == "sqlite"
                    else pg_insert
                )
                stmt = insert_update(SuggestionCache).values(
                    tenant_id=context.tenant_id,
                    checksum=request.checksum,
                    extractor=request.extractor,
                    pages_key=str(request.pages),
                    extraction_result={
                        "text": result["full_text"],
                        "pages_extracted": result["pages_extracted"],
                    },
                )
                stmt = stmt.on_conflict_do_update(
                    index_elements=["tenant_id", "checksum", "extractor", "pages_key"],
                    set_={
                        "extraction_result": stmt.excluded.extraction_result,
                        "updated": datetime.now(UTC),
                    },
                )
                session.exec(stmt)
                session.commit()
        except SQLAlchemyError:
            logger.exception("Error writing extraction cache")

    return ExtractPdfContentResponse(
        text=result["full_text"],
        pages_extracted=result["pages_extracted"],
        extractor=request.extractor,
    )

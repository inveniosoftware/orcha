# SPDX-FileCopyrightText: 2026 CERN.
# SPDX-License-Identifier: MIT

FROM python:3.14-slim-bookworm

# Install Tesseract so PyMuPDF can OCR scanned PDFs that have no text layer.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

# Install uv.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv

# Copy the application into the container.
COPY . /app

# Install the application dependencies.
WORKDIR /app
RUN uv sync --locked --no-cache --extra langfuse

# Run the application.
CMD ["/app/.venv/bin/fastapi", "run", "app/main.py", "--port", "8000"]

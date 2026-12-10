# Use the official Python base image
FROM python:3.12-slim

# Set working directory
WORKDIR /app

# Install system dependencies + Node.js (required for notion-mcp-server)
# hadolint ignore=DL3008
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    curl \
    nodejs \
    npm \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g @notionhq/notion-mcp-server@2.6.1

# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Copy pyproject.toml and the lock first for better layer caching (m6-deploy D2)
COPY pyproject.toml uv.lock ./

# Install Python dependencies exactly as locked (deploy/lock_agents.py)
RUN uv sync --frozen --no-install-project --no-dev

# Copy application code
COPY . .

# Create a non-root user
RUN useradd -m -u 1000 appuser && chown -R appuser:appuser /app
USER appuser

# Set environment variables
ENV PYTHONUNBUFFERED=1
ENV PORT=8080
ENV HOST=0.0.0.0

# Expose the port Cloud Run will use
EXPOSE 8080

# Run the A2A server
# --frozen: never re-resolve at start-up
CMD ["uv", "run", "--frozen", "python", "agent.py"]

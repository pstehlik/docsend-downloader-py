FROM mcr.microsoft.com/playwright/python:v1.41.0-jammy

# Create non-root user
RUN useradd -m appuser

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Playwright browsers and system deps are included in the base image
COPY app/ ./app/

# Ensure appuser owns the app directory
RUN chown -R appuser:appuser /app

# Switch to non-root user for running
USER appuser

# Render.com uses PORT env variable, default to 8000 for local dev
ENV PORT=8000

EXPOSE ${PORT}

# Use shell form to expand PORT variable
# Render.com will set PORT automatically
CMD uvicorn app.main:app --host 0.0.0.0 --port ${PORT}

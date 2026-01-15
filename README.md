# DocSend PDF Downloader

A FastAPI-based service that downloads DocSend slide decks as PDF files using browser automation.

## Features

- Downloads DocSend presentations as PDF files
- Supports email-based authentication with passcode verification
- Two-phase authentication flow for secure access
- Headless browser automation using Playwright
- Docker support for easy deployment
- RESTful API with automatic documentation

## Prerequisites

- Python 3.11 or higher (for local installation)
- Docker and Docker Compose (for containerized deployment)

## Installation

### Option 1: Docker (Recommended)

1. Clone the repository:
```bash
git clone <repository-url>
cd docsend-downloader-py
```

2. Build and run with Docker Compose:
```bash
docker-compose up --build
```

The API will be available at `http://localhost:8000`

**Hot Reload:** The Docker setup includes auto-reload enabled. Changes to files in the `app/` directory will automatically restart the server without needing to rebuild or restart the container.

### Option 2: Local Installation

1. Clone the repository:
```bash
git clone <repository-url>
cd docsend-downloader-py
```

2. Create a virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. Install dependencies:
```bash
pip install -r requirements.txt
```

4. Install Playwright browsers:
```bash
playwright install chromium
playwright install-deps chromium
```

5. Run the application:
```bash
python -m app.main
```

Or with uvicorn:
```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Both methods include auto-reload enabled, so code changes will automatically restart the server.

### Option 3: Render.com (Docker)

1. Create a new Web Service on Render and connect this repository.
2. Render will detect `render.yaml` and build using the `Dockerfile`.
3. Deploy. The service will listen on the `PORT` Render provides.
4. Render health check URL: `/health`

## Usage

### API Endpoints

#### Health Check
```bash
GET /health
```

#### Download DocSend Document

The download process uses a two-phase authentication flow:

**Phase 1: Initiate Authentication**

Send a POST request with the DocSend URL and your email:

```bash
curl -X POST http://localhost:8000/api/v1/download \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://docsend.com/view/xxxxx",
    "email": "your-email@example.com"
  }'
```

Response (if passcode required):
```json
{
  "status": "awaiting_passcode",
  "session_id": "abc123...",
  "message": "Passcode sent to your email. Please call again with passcode and session_id."
}
```

If no passcode is required, the PDF will be returned directly.

**Phase 2: Complete Download with Passcode**

After receiving the passcode in your email, make another request:

```bash
curl -X POST http://localhost:8000/api/v1/download \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://docsend.com/view/xxxxx",
    "email": "your-email@example.com",
    "passcode": "123456",
    "session_id": "abc123..."
  }' \
  --output document.pdf
```

The response will be a PDF file.

### Interactive API Documentation

Once the server is running, visit:
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

## Configuration

Environment variables (set in `docker-compose.yml` or `.env`):

- `BROWSER_TIMEOUT_MS`: Browser operation timeout in milliseconds (default: 30000)
- `SESSION_TTL_SECONDS`: Session time-to-live in seconds (default: 300)
- `HOST`: Server host (default: 0.0.0.0)
- `PORT`: Server port (default: 8000)

## Project Structure

```
docsend-downloader-py/
├── app/
│   ├── api/
│   │   ├── routes.py          # API endpoint definitions
│   │   └── schemas.py         # Pydantic request/response models
│   ├── exceptions/
│   │   └── errors.py          # Custom exception classes
│   ├── services/
│   │   ├── docsend_scraper.py # Browser automation logic
│   │   └── session_manager.py # Session management
│   ├── config.py              # Application configuration
│   └── main.py                # FastAPI application entry point
├── Dockerfile                 # Docker image definition
├── docker-compose.yml         # Docker Compose configuration
└── requirements.txt           # Python dependencies
```

## Error Handling

The API returns appropriate HTTP status codes:

- `200 OK`: Successful PDF download
- `401 Unauthorized`: Invalid passcode
- `403 Forbidden`: Access denied to document
- `404 Not Found`: Document not found
- `410 Gone`: Session expired
- `422 Unprocessable Entity`: Failed to extract slides
- `500 Internal Server Error`: PDF generation or other internal errors

## License

MIT License - see [LICENSE](LICENSE) for details.

## Contributing

[Add contribution guidelines here]

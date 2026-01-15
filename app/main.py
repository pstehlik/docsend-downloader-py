"""FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from playwright.async_api import async_playwright

from app.api.routes import router
from app.config import settings, setup_logging
from app.services.docsend_scraper import DocSendScraper
from app.services.session_manager import SessionManager

# Initialize logging
setup_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage browser lifecycle."""
    # Startup
    logger.info("Starting DocSend PDF Downloader...")
    logger.info(f"Debug mode: {settings.debug}")
    logger.info(f"Debug screenshots: {settings.debug_screenshots}")

    playwright = await async_playwright().start()
    browser = await playwright.chromium.launch(
        headless=True,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage",
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-infobars",
            "--window-size=1920,1080",
            "--start-maximized",
        ]
    )
    logger.info("Browser launched successfully with anti-detection args")

    session_manager = SessionManager()
    scraper = DocSendScraper(browser, session_manager)

    # Store in app state for access in routes
    app.state.playwright = playwright
    app.state.browser = browser
    app.state.session_manager = session_manager
    app.state.scraper = scraper

    logger.info("Application startup complete")
    yield

    # Shutdown
    logger.info("Shutting down...")
    await session_manager.close_all()
    await browser.close()
    await playwright.stop()
    logger.info("Shutdown complete")


app = FastAPI(
    title="DocSend PDF Downloader",
    description="Download DocSend slide decks as PDFs",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(router, prefix="/api/v1")


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=True,
    )

import logging
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings."""

    # Debug mode
    debug: bool = False
    debug_screenshots: bool = False  # Save screenshots at each step
    debug_screenshot_dir: str = "/tmp/docsend_debug"

    # Playwright timeouts (milliseconds)
    browser_timeout_ms: int = 30000
    navigation_timeout_ms: int = 60000

    # Session management
    session_ttl_seconds: int = 300  # 5 minutes for passcode entry

    # PDF generation
    image_download_timeout_seconds: int = 30
    max_slides: int = 500  # Safety limit

    # Server
    host: str = "0.0.0.0"
    port: int = 8000

    # Logging
    log_level: str = "INFO"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()


def setup_logging():
    """Configure logging based on settings."""
    level = logging.DEBUG if settings.debug else getattr(logging, settings.log_level.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    # Set playwright to WARNING unless in debug mode
    if not settings.debug:
        logging.getLogger("playwright").setLevel(logging.WARNING)

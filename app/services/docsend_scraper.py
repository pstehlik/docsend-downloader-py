"""DocSend scraper using Playwright for browser automation."""

import asyncio
import logging
import os
import uuid
from datetime import datetime
from typing import Optional
from urllib.parse import urlparse

from playwright.async_api import Browser, Page, BrowserContext

from app.config import settings
from app.exceptions.errors import (
    AuthenticationError,
    DocumentNotFoundError,
    InvalidPasscodeError,
    SessionExpiredError,
    SlideExtractionError,
)
from app.services.session_manager import SessionManager
from app.services.pdf_generator import PDFGenerator

logger = logging.getLogger(__name__)


class DocSendScraper:
    """Scrapes DocSend documents and generates PDFs."""

    def __init__(self, browser: Browser, session_manager: SessionManager):
        self.browser = browser
        self.session_manager = session_manager
        self.pdf_generator = PDFGenerator()
        self._screenshot_counter = 0
        self._current_session_dir: Optional[str] = None

        # Create debug directory if debug screenshots enabled
        if settings.debug_screenshots:
            os.makedirs(settings.debug_screenshot_dir, exist_ok=True)
            logger.debug(f"Debug directory: {settings.debug_screenshot_dir}")

    def _create_session_debug_dir(self) -> str:
        """Create a unique directory for this request session's debug output."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        session_id = str(uuid.uuid4())[:8]
        dir_name = f"{timestamp}_{session_id}"
        session_dir = os.path.join(settings.debug_screenshot_dir, dir_name)
        os.makedirs(session_dir, exist_ok=True)
        self._current_session_dir = session_dir
        self._screenshot_counter = 0
        logger.info(f"Debug session directory: {session_dir}")
        return session_dir

    async def _save_screenshot(self, page: Page, step_name: str) -> None:
        """Save a screenshot for debugging if enabled."""
        if not settings.debug_screenshots or not self._current_session_dir:
            return

        self._screenshot_counter += 1
        filename = f"{self._screenshot_counter:03d}_{step_name}.png"
        filepath = os.path.join(self._current_session_dir, filename)

        try:
            await page.screenshot(path=filepath, full_page=True)
            logger.debug(f"Screenshot saved: {filepath}")
        except Exception as e:
            logger.warning(f"Failed to save screenshot: {e}")

    async def _save_html(self, page: Page, step_name: str) -> None:
        """Save the full HTML of the page for debugging if enabled."""
        if not settings.debug_screenshots or not self._current_session_dir:
            return

        filename = f"{self._screenshot_counter:03d}_{step_name}.html"
        filepath = os.path.join(self._current_session_dir, filename)

        try:
            html_content = await page.content()
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(html_content)
            logger.debug(f"HTML saved: {filepath}")
        except Exception as e:
            logger.warning(f"Failed to save HTML: {e}")

    async def _save_debug_state(self, page: Page, step_name: str) -> None:
        """Save both screenshot and HTML for a step."""
        await self._save_screenshot(page, step_name)
        await self._save_html(page, step_name)

    async def _apply_stealth(self, page: Page) -> None:
        """Apply stealth patches to avoid bot detection."""
        # These scripts run before any page scripts to mask automation
        await page.add_init_script("""
            // Mask webdriver property
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined,
            });

            // Mask automation-related properties
            Object.defineProperty(navigator, 'plugins', {
                get: () => [
                    { name: 'Chrome PDF Plugin', filename: 'internal-pdf-viewer' },
                    { name: 'Chrome PDF Viewer', filename: 'mhjfbmdgcfjbbpaeojofohoefgiehjai' },
                    { name: 'Native Client', filename: 'internal-nacl-plugin' },
                ],
            });

            // Mask languages
            Object.defineProperty(navigator, 'languages', {
                get: () => ['en-US', 'en'],
            });

            // Fix permissions API
            const originalQuery = window.navigator.permissions.query;
            window.navigator.permissions.query = (parameters) => (
                parameters.name === 'notifications' ?
                    Promise.resolve({ state: Notification.permission }) :
                    originalQuery(parameters)
            );

            // Mask chrome runtime
            window.chrome = {
                runtime: {},
            };

            // Fix iframe contentWindow
            const originalAttachShadow = Element.prototype.attachShadow;
            Element.prototype.attachShadow = function(init) {
                if (init && init.mode === 'closed') {
                    init.mode = 'open';
                }
                return originalAttachShadow.call(this, init);
            };

            // Randomize canvas fingerprint slightly
            const originalToDataURL = HTMLCanvasElement.prototype.toDataURL;
            HTMLCanvasElement.prototype.toDataURL = function(type) {
                if (type === 'image/png' && this.width === 220 && this.height === 30) {
                    // This is likely a fingerprint canvas, add noise
                    const context = this.getContext('2d');
                    const imageData = context.getImageData(0, 0, this.width, this.height);
                    for (let i = 0; i < imageData.data.length; i += 4) {
                        imageData.data[i] = imageData.data[i] ^ (Math.random() > 0.5 ? 1 : 0);
                    }
                    context.putImageData(imageData, 0, 0);
                }
                return originalToDataURL.apply(this, arguments);
            };

            // Mask WebGL vendor/renderer
            const getParameter = WebGLRenderingContext.prototype.getParameter;
            WebGLRenderingContext.prototype.getParameter = function(parameter) {
                if (parameter === 37445) {
                    return 'Intel Inc.';
                }
                if (parameter === 37446) {
                    return 'Intel Iris OpenGL Engine';
                }
                return getParameter.apply(this, arguments);
            };
        """)
        logger.debug("Stealth patches applied")

    async def _log_page_state(self, page: Page, context: str) -> None:
        """Log current page state for debugging."""
        try:
            url = page.url
            title = await page.title()
            logger.debug(f"[{context}] URL: {url}")
            logger.debug(f"[{context}] Title: {title}")

            # Log key elements presence
            prompt = await page.query_selector("#prompt")
            email_input = await page.query_selector('input[type="email"]')
            passcode_input = await page.query_selector('input[name="link_auth_form[passcode]"]')
            page_label = await page.query_selector(".page-label")

            logger.debug(f"[{context}] #prompt present: {prompt is not None}")
            logger.debug(f"[{context}] email input present: {email_input is not None}")
            logger.debug(f"[{context}] passcode input present: {passcode_input is not None}")
            logger.debug(f"[{context}] .page-label present: {page_label is not None}")

            if page_label:
                label_text = await page_label.inner_text()
                logger.debug(f"[{context}] page-label text: '{label_text}'")

            # Log page HTML snippet for deep debugging
            if settings.debug:
                body_html = await page.evaluate("() => document.body.innerHTML.substring(0, 2000)")
                logger.debug(f"[{context}] Body HTML (first 2000 chars): {body_html}")

        except Exception as e:
            logger.warning(f"Failed to log page state: {e}")

    async def _dismiss_cookie_banner(self, page: Page) -> None:
        """Try to dismiss cookie/CCPA consent banners that may block interaction."""
        logger.debug("Attempting to dismiss cookie/consent banners...")

        # Try various common cookie consent dismissal methods
        dismiss_selectors = [
            # DocSend/Dropbox CCPA banner - try to hide/remove the iframe
            "#ccpa-iframe",
            # Common cookie consent buttons
            "button:has-text('Accept')",
            "button:has-text('Accept All')",
            "button:has-text('Accept Cookies')",
            "button:has-text('Got it')",
            "button:has-text('OK')",
            "button:has-text('I agree')",
            "[data-testid='cookie-accept']",
            ".cookie-accept",
            "#cookie-accept",
        ]

        for selector in dismiss_selectors:
            try:
                element = await page.query_selector(selector)
                if element:
                    if selector == "#ccpa-iframe":
                        # Hide the iframe instead of clicking it
                        await page.evaluate("""
                            const iframe = document.getElementById('ccpa-iframe');
                            if (iframe) {
                                iframe.style.display = 'none';
                                iframe.remove();
                            }
                        """)
                        logger.debug("Removed CCPA iframe")
                    else:
                        await element.click()
                        logger.debug(f"Clicked dismiss button: {selector}")
                    await page.wait_for_timeout(500)  # Brief pause after dismissal
            except Exception as e:
                logger.debug(f"Could not dismiss with {selector}: {e}")

        # Also try to remove any overlays that might block interaction
        await page.evaluate("""
            // Remove common overlay elements
            const overlays = document.querySelectorAll('[class*="overlay"], [class*="modal"], [class*="banner"], [id*="cookie"], [id*="consent"]');
            overlays.forEach(el => {
                if (el.style.position === 'fixed' || el.style.position === 'absolute') {
                    el.style.display = 'none';
                }
            });

            // Remove the CCPA iframe if still present
            const ccpaIframe = document.getElementById('ccpa-iframe');
            if (ccpaIframe) {
                ccpaIframe.remove();
            }
        """)
        logger.debug("Attempted to remove overlay elements")

    async def _create_browser_context(self):
        """Create a new browser context with stealth settings."""
        context = await self.browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1920, "height": 1080},
            locale="en-US",
            timezone_id="America/New_York",
            color_scheme="light",
            java_script_enabled=True,
        )
        page = await context.new_page()
        await self._apply_stealth(page)
        return context, page

    async def _check_for_errors(self, page) -> tuple[bool, str]:
        """
        Check for common error conditions on the page.

        Returns:
            Tuple of (has_error, error_message)
        """
        try:
            title = await page.title()
            content = await page.content()

            # Check for CloudFront/CDN blocks
            if "403" in title or "403 ERROR" in content:
                return True, "Access blocked by CloudFront (403). The site may be detecting bot traffic."

            if "Access Denied" in title or "Access Denied" in content:
                return True, "Access Denied. The site may be blocking automated access."

            # Check for rate limiting
            if "429" in title or "Too Many Requests" in content:
                return True, "Rate limited (429). Too many requests."

            # Check for service unavailable
            if "503" in title or "Service Unavailable" in content:
                return True, "Service unavailable (503). DocSend may be experiencing issues."

            # Check for general errors
            if "ERROR" in title and "DocSend" not in title:
                return True, f"Page error detected: {title}"

            return False, ""
        except Exception as e:
            logger.warning(f"Error checking for page errors: {e}")
            return False, ""

    async def _navigate_with_retry(self, page, url: str, max_retries: int = 2) -> bool:
        """
        Navigate to URL with retry logic for transient failures.

        Returns:
            True if navigation succeeded, False otherwise
        """
        last_error = None

        for attempt in range(max_retries):
            try:
                logger.info(f"Navigation attempt {attempt + 1}/{max_retries} to {url}")

                response = await page.goto(
                    url,
                    wait_until="domcontentloaded",  # Less strict than networkidle
                    timeout=settings.navigation_timeout_ms,
                )

                # Check response status
                if response:
                    status = response.status
                    logger.debug(f"Navigation response status: {status}")

                    if status == 403:
                        logger.warning("Got 403 Forbidden - may be blocked")
                    elif status >= 500:
                        logger.warning(f"Got server error {status}")
                        if attempt < max_retries - 1:
                            await page.wait_for_timeout(2000)  # Wait before retry
                            continue

                # Wait a bit for dynamic content
                await page.wait_for_timeout(1000)

                # Try to wait for network to settle
                try:
                    await page.wait_for_load_state("networkidle", timeout=10000)
                except Exception:
                    logger.debug("networkidle timeout - continuing anyway")

                return True

            except Exception as e:
                last_error = e
                error_str = str(e)
                logger.warning(f"Navigation attempt {attempt + 1} failed: {error_str}")

                # Check if it's a fatal error that shouldn't be retried
                if "Target page, context or browser has been closed" in error_str:
                    logger.error("Browser crashed during navigation")
                    raise  # Re-raise to trigger browser recreation
                elif "net::ERR_" in error_str:
                    logger.error(f"Network error: {error_str}")
                    if attempt < max_retries - 1:
                        await page.wait_for_timeout(2000)

        if last_error:
            raise last_error
        return False

    async def initiate_authentication(self, url: str, email: str) -> str:
        """
        Navigate to DocSend URL and initiate email authentication.

        Args:
            url: The DocSend document URL
            email: User's email address

        Returns:
            Session ID for subsequent passcode entry

        Raises:
            DocumentNotFoundError: If document doesn't exist
            AuthenticationError: If authentication fails
        """
        logger.info(f"=== Starting authentication for URL: {url} ===")
        logger.info(f"Email: {email}")

        # Create session debug directory
        if settings.debug_screenshots:
            self._create_session_debug_dir()

        # Try up to 2 times with fresh browser context (handles browser crashes)
        context = None
        page = None
        last_error = None

        for browser_attempt in range(2):
            try:
                if browser_attempt > 0:
                    logger.info(f"Retrying with fresh browser context (attempt {browser_attempt + 1})")
                    # Wait a bit before retry to avoid rate limiting
                    await asyncio.sleep(2)

                context, page = await self._create_browser_context()
                logger.debug("Browser context and page created with stealth settings")

                # Navigate to the document with retry logic
                logger.info(f"Navigating to {url}...")
                await self._navigate_with_retry(page, url)
                logger.info("Navigation complete")

                await self._save_debug_state(page, "01_after_navigation")
                await self._log_page_state(page, "after_navigation")

                # Check for error pages
                has_error, error_msg = await self._check_for_errors(page)
                if has_error:
                    logger.error(f"Error detected: {error_msg}")
                    await self._save_debug_state(page, "ERROR_page_error")
                    if browser_attempt < 1:
                        await context.close()
                        context = None
                        page = None
                        continue  # Retry with fresh context
                    raise AuthenticationError(error_msg)

                # Try to dismiss any cookie/consent banners
                await self._dismiss_cookie_banner(page)
                await self._save_debug_state(page, "02_after_cookie_dismiss")

                # Continue with the rest of authentication...
                break  # Success - exit retry loop

            except Exception as e:
                last_error = e
                error_str = str(e)
                logger.error(f"Browser attempt {browser_attempt + 1} failed: {error_str}")

                # Save error state if possible
                try:
                    if page:
                        await self._save_debug_state(page, f"ERROR_attempt_{browser_attempt + 1}")
                except Exception:
                    pass

                # Close context on failure
                if context:
                    try:
                        await context.close()
                    except Exception:
                        pass
                    context = None
                    page = None

                # Check if we should retry
                if "Target page, context or browser has been closed" in error_str:
                    if browser_attempt < 1:
                        logger.info("Browser crashed - will retry with fresh context")
                        continue
                    else:
                        raise AuthenticationError(
                            "Browser crashed repeatedly. The site may be blocking automated access. "
                            "Try again later or check if the URL is valid."
                        )
                else:
                    # Non-retryable error
                    raise

        # Safety check - ensure we have valid context and page
        if not context or not page:
            raise AuthenticationError("Failed to establish browser session after retries")

        # Continue with authentication
        try:

            # Check if document exists (look for 404 indicators)
            is_404 = await self._is_not_found(page)
            logger.debug(f"404 check result: {is_404}")
            if is_404:
                logger.error("Document not found (404)")
                await context.close()
                raise DocumentNotFoundError("Document not found")

            # Check if slide viewer is already loaded (document accessible without auth)
            # Wait a bit to see if the page loads the viewer or shows auth prompt
            logger.debug("Waiting for .page-label or email input...")
            try:
                await page.wait_for_selector(
                    ".page-label, input[type='email']",
                    timeout=5000
                )
                logger.debug("Found .page-label or email input")
            except Exception as e:
                logger.debug(f"Timeout waiting for initial elements: {e}")

            await self._save_debug_state(page, "03_after_initial_wait")
            await self._log_page_state(page, "after_initial_wait")

            # Check if already authenticated (viewer loaded without prompt)
            is_auth = await self._is_authenticated(page)
            logger.info(f"_is_authenticated check (no #prompt): {is_auth}")

            if is_auth:
                # Verify the viewer is actually loaded by checking for page-label
                has_viewer = await page.query_selector(".page-label")
                logger.debug(f"Has .page-label viewer: {has_viewer is not None}")
                if has_viewer:
                    # Can download directly without passcode
                    logger.info("Document accessible without auth - downloading directly")
                    pdf_bytes = await self._extract_and_generate(page, url)
                    await context.close()
                    # Return special marker indicating direct download is possible
                    return f"DIRECT:{pdf_bytes.hex()}"

            # Enter email to trigger passcode (or get direct access)
            logger.info("Looking for email input field...")

            # Remove modal backdrop that might block interaction
            await page.evaluate("""
                // Remove modal backdrop
                const backdrop = document.querySelector('.modal-backdrop');
                if (backdrop) backdrop.remove();

                // Ensure modal is fully visible
                const modal = document.getElementById('prompt');
                if (modal) {
                    modal.style.display = 'block';
                    modal.classList.add('in');
                }
            """)
            logger.debug("Removed modal backdrop if present")

            # Use specific ID selector for the email field
            email_input = await page.query_selector('#link_auth_form_email')
            if not email_input:
                # Fallback to generic selector
                email_input = await page.query_selector(
                    'input[type="email"], input[name="link_auth_form[email]"]'
                )
            logger.debug(f"Email input found: {email_input is not None}")

            if email_input:
                logger.info(f"Entering email: {email}")

                # Use JavaScript to fill the form directly - bypasses actionability checks
                await page.evaluate(f"""
                    const input = document.getElementById('link_auth_form_email') ||
                                  document.querySelector('input[name="link_auth_form[email]"]');
                    if (input) {{
                        input.focus();
                        input.value = "{email}";
                        input.dispatchEvent(new Event('input', {{ bubbles: true }}));
                        input.dispatchEvent(new Event('change', {{ bubbles: true }}));
                    }}
                """)
                logger.debug("Email entered via JavaScript")
                await self._save_debug_state(page, "04_after_email_entry")

                # Find and click the submit button using JavaScript
                logger.info("Clicking submit button...")
                await page.evaluate("""
                    // Find the Continue button in the auth form
                    const form = document.getElementById('new_link_auth_form') ||
                                 document.querySelector('.js-email-sniffing-auth-form');
                    if (form) {
                        const submitBtn = form.querySelector('button[type="submit"]');
                        if (submitBtn) {
                            submitBtn.click();
                        }
                    }
                """)
                logger.debug("Submit button clicked via JavaScript")

                # Wait for navigation/response
                logger.debug("Waiting for networkidle after submit...")
                await page.wait_for_load_state("networkidle")
                logger.info("Submit complete (networkidle)")

                await self._save_debug_state(page, "05_after_email_submit")
                await self._log_page_state(page, "after_email_submit")

                # Wait to see if we get direct access or need passcode
                # Check for either the viewer loading or passcode input appearing
                logger.debug("Waiting for .page-label or passcode input...")
                try:
                    await page.wait_for_selector(
                        ".page-label, input[name='link_auth_form[passcode]']",
                        timeout=5000
                    )
                    logger.debug("Found .page-label or passcode input")
                except Exception as e:
                    logger.debug(f"Timeout waiting for post-email elements: {e}")

                await self._save_debug_state(page, "06_after_post_email_wait")
                await self._log_page_state(page, "after_post_email_wait")

                # Check if email-only auth granted access (viewer loaded, no passcode prompt)
                passcode_input = await page.query_selector(
                    'input[name="link_auth_form[passcode]"], input[type="text"]:not([type="email"])'
                )
                viewer_loaded = await page.query_selector(".page-label")

                logger.info(f"Post-email state - passcode_input: {passcode_input is not None}, viewer_loaded: {viewer_loaded is not None}")

                if viewer_loaded and not passcode_input:
                    # Email-only auth - viewer is loaded, no passcode needed
                    logger.info("Email-only auth succeeded - viewer loaded, no passcode needed")
                    pdf_bytes = await self._extract_and_generate(page, url)
                    await context.close()
                    return f"DIRECT:{pdf_bytes.hex()}"
                else:
                    logger.info(f"Passcode appears to be required (viewer_loaded={viewer_loaded is not None}, passcode_input={passcode_input is not None})")
            else:
                logger.warning("No email input found on page!")
                await self._log_page_state(page, "no_email_input")

            # Passcode required - store context for passcode entry
            logger.info("Creating session for passcode entry...")
            session_id = await self.session_manager.create_session(context, url)
            logger.info(f"Session created: {session_id}")
            return session_id

        except DocumentNotFoundError:
            if context:
                try:
                    await context.close()
                except Exception:
                    pass
            raise
        except Exception as e:
            logger.exception(f"Authentication failed with exception: {e}")
            if context:
                try:
                    await context.close()
                except Exception:
                    pass
            raise AuthenticationError(f"Failed to initiate authentication: {e}")

    async def complete_with_passcode(
        self, session_id: str, passcode: str
    ) -> bytes:
        """
        Complete authentication with passcode and download PDF.

        Args:
            session_id: Session ID from initiate_authentication
            passcode: The passcode received via email

        Returns:
            PDF file as bytes

        Raises:
            SessionExpiredError: If session has expired
            InvalidPasscodeError: If passcode is invalid
        """
        context = await self.session_manager.get_session(session_id)
        if not context:
            raise SessionExpiredError("Session expired. Please start over.")

        url = self.session_manager.get_url(session_id)
        if not url:
            raise SessionExpiredError("Session URL not found.")

        try:
            page = context.pages[0] if context.pages else await context.new_page()

            # Enter passcode
            passcode_input = await page.query_selector(
                'input[type="text"][name="link_auth_form[passcode]"], '
                'input[type="text"]:not([name="link_auth_form[email]"])'
            )
            if passcode_input:
                await passcode_input.fill(passcode)
                submit_btn = await page.query_selector(
                    'button[type="submit"], input[type="submit"]'
                )
                if submit_btn:
                    await submit_btn.click()
                    await page.wait_for_load_state("networkidle")

            # Verify authentication succeeded
            if not await self._is_authenticated(page):
                raise InvalidPasscodeError("Invalid passcode")

            # Extract slides and generate PDF
            pdf_bytes = await self._extract_and_generate(page, url)
            return pdf_bytes

        finally:
            await self.session_manager.remove_session(session_id)

    async def download_direct(self, url: str) -> bytes:
        """
        Download a DocSend document that doesn't require authentication.

        Args:
            url: The DocSend document URL

        Returns:
            PDF file as bytes
        """
        context = await self.browser.new_context()
        page = await context.new_page()

        try:
            await page.goto(
                url,
                wait_until="networkidle",
                timeout=settings.navigation_timeout_ms,
            )

            if await self._is_not_found(page):
                raise DocumentNotFoundError("Document not found")

            if not await self._is_authenticated(page):
                raise AuthenticationError("Document requires authentication")

            return await self._extract_and_generate(page, url)

        finally:
            await context.close()

    async def _is_authenticated(self, page: Page) -> bool:
        """
        Check if user is authenticated.

        Mirrors JS: document.getElementById("prompt") == null
        """
        prompt = await page.query_selector("#prompt")
        return prompt is None

    async def _is_not_found(self, page: Page) -> bool:
        """Check if document returns 404."""
        # Look for common 404 indicators
        not_found = await page.query_selector(".error-404, .not-found")
        if not_found:
            return True

        # Check page title for error indicators
        title = await page.title()
        if "not found" in title.lower() or "404" in title:
            return True

        return False

    async def _get_slide_count(self, page: Page) -> int:
        """
        Extract total slide count from page.

        Tries multiple methods:
        1. Toolbar page indicator (format: "1 / 15")
        2. Page label in modal (format: "15 PAGES")
        3. JavaScript evaluation
        """
        logger.debug("Getting slide count...")

        # Method 1: Try toolbar page indicator first (most reliable in current DocSend)
        try:
            toolbar_indicator = await page.query_selector(".toolbar-page-indicator")
            if toolbar_indicator:
                text = await toolbar_indicator.inner_text()
                logger.debug(f"Toolbar indicator text: '{text}'")
                # Format is "1 / 15" - get the second number
                if "/" in text:
                    total = text.split("/")[1].strip()
                    count = int(total)
                    logger.info(f"Slide count from toolbar: {count}")
                    return count
        except Exception as e:
            logger.debug(f"Toolbar method failed: {e}")

        # Method 2: Try page-label element (may be in a modal)
        try:
            # Wait briefly for page-label
            await page.wait_for_selector(".page-label", timeout=3000)
            label = await page.query_selector(".page-label")
            if label:
                text = await label.inner_text()
                logger.debug(f"Page label text: '{text}'")
                parts = text.strip().split()
                if "of" in parts:
                    # "1 of 15" format
                    count = int(parts[parts.index("of") + 1])
                    logger.info(f"Slide count from page-label (of format): {count}")
                    return count
                elif "PAGES" in text.upper():
                    # "15 PAGES" format
                    count = int(parts[0])
                    logger.info(f"Slide count from page-label (PAGES format): {count}")
                    return count
                else:
                    # Just a number
                    count = int(parts[0])
                    logger.info(f"Slide count from page-label (number only): {count}")
                    return count
        except Exception as e:
            logger.debug(f"Page-label method failed: {e}")

        # Method 3: Try JavaScript evaluation to find page count
        try:
            count = await page.evaluate("""
                () => {
                    // Try toolbar indicator
                    const toolbar = document.querySelector('.toolbar-page-indicator');
                    if (toolbar) {
                        const text = toolbar.innerText;
                        const match = text.match(/\\/ (\\d+)/);
                        if (match) return parseInt(match[1]);
                    }

                    // Try page-label
                    const pageLabel = document.querySelector('.page-label');
                    if (pageLabel) {
                        const text = pageLabel.innerText;
                        const match = text.match(/(\\d+)/);
                        if (match) return parseInt(match[1]);
                    }

                    // Try page-grid items count
                    const pageGrid = document.querySelectorAll('.document-thumb-container');
                    if (pageGrid.length > 0) return pageGrid.length;

                    return null;
                }
            """)
            if count:
                logger.info(f"Slide count from JavaScript: {count}")
                return count
        except Exception as e:
            logger.debug(f"JavaScript method failed: {e}")

        raise SlideExtractionError(
            "Could not find slide count. The document may not have loaded properly, "
            "or the page structure has changed."
        )

    async def _get_slide_image_urls(
        self, page: Page, base_url: str, num_slides: int
    ) -> list[str]:
        """
        Fetch image URLs for all slides via page_data API.

        Mirrors JS: fetch(metadataEndpoint + String(i)).then(r => r.json()).then(d => d.imageUrl)
        """
        # Normalize URL (strip query params and trailing slash)
        parsed = urlparse(base_url)
        clean_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/")
        metadata_endpoint = f"{clean_url}/page_data/"

        image_urls = []
        for i in range(1, num_slides + 1):
            url = f"{metadata_endpoint}{i}"

            # Use page.evaluate to make fetch request with cookies
            data = await page.evaluate(
                f"""
                async () => {{
                    const response = await fetch("{url}");
                    if (!response.ok) {{
                        throw new Error(`HTTP ${{response.status}}`);
                    }}
                    return await response.json();
                }}
                """
            )

            if "imageUrl" not in data:
                raise SlideExtractionError(f"Slide {i} metadata missing imageUrl")

            image_urls.append(data["imageUrl"])

        return image_urls

    async def _get_filename(self, page: Page) -> str:
        """
        Extract filename from page metadata.

        Mirrors JS logic from ModifyDocSendView.js line 20
        """
        # Try contact-card_description first
        desc = await page.query_selector(".contact-card_description")
        if desc:
            text = await desc.inner_text()
            # Remove quotes and add " Deck" suffix
            name = text.strip().strip('"').strip("'")
            if name:
                return f"{name} Deck"

        # Try contact-card_email
        email_link = await page.query_selector(".contact-card_email")
        if email_link:
            href = await email_link.get_attribute("href")
            if href and "@" in href:
                # Extract domain from mailto:user@domain.com
                domain = href.split("@")[1].split(".")[0]
                if domain:
                    return f"{domain} Deck"

        return "slidedeck"

    async def _extract_and_generate(self, page: Page, url: str) -> bytes:
        """Extract slide URLs and generate PDF."""
        # Get slide count
        num_slides = await self._get_slide_count(page)

        if num_slides > settings.max_slides:
            raise SlideExtractionError(
                f"Document has {num_slides} slides, exceeds limit of {settings.max_slides}"
            )

        # Get image URLs
        image_urls = await self._get_slide_image_urls(page, url, num_slides)

        # Get filename for the PDF
        filename = await self._get_filename(page)

        # Generate PDF
        pdf_bytes = await self.pdf_generator.generate_pdf(image_urls)

        return pdf_bytes

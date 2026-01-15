#!/usr/bin/env python3
"""
Integration test for DocSend PDF Downloader.

Run with: python test_integration.py

Assumes the server is running on localhost:8000
Start server with: DEBUG=true DEBUG_SCREENSHOTS=true uvicorn app.main:app --reload
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime

import httpx

# Test configuration
DEFAULT_URL = "https://docsend.com/view/XXXXXX"
DEFAULT_EMAIL = "user@aol.com"
API_ENDPOINT = "http://localhost:8000/api/v1/download"
HEALTH_ENDPOINT = "http://localhost:8000/health"
DEBUG_DIR = "/tmp/docsend_debug"


def print_header(msg: str):
    print(f"\n{'='*60}")
    print(f"  {msg}")
    print(f"{'='*60}\n")


def print_success(msg: str):
    print(f"\033[92m[SUCCESS]\033[0m {msg}")


def print_error(msg: str):
    print(f"\033[91m[ERROR]\033[0m {msg}")


def print_info(msg: str):
    print(f"\033[94m[INFO]\033[0m {msg}")


def print_warning(msg: str):
    print(f"\033[93m[WARNING]\033[0m {msg}")


def check_server_health() -> bool:
    """Check if the server is running and healthy."""
    try:
        response = httpx.get(HEALTH_ENDPOINT, timeout=5)
        return response.status_code == 200
    except Exception as e:
        print_error(f"Server health check failed: {e}")
        return False


def get_latest_debug_dir() -> str | None:
    """Get the most recent debug session directory."""
    if not os.path.exists(DEBUG_DIR):
        return None

    dirs = [d for d in os.listdir(DEBUG_DIR) if os.path.isdir(os.path.join(DEBUG_DIR, d))]
    if not dirs:
        return None

    # Sort by name (which includes timestamp)
    dirs.sort(reverse=True)
    return os.path.join(DEBUG_DIR, dirs[0])


def list_debug_files(debug_dir: str):
    """List files in the debug directory."""
    if not debug_dir or not os.path.exists(debug_dir):
        print_warning("No debug directory found")
        return

    print_info(f"Debug files in {debug_dir}:")
    files = sorted(os.listdir(debug_dir))
    for f in files:
        filepath = os.path.join(debug_dir, f)
        size = os.path.getsize(filepath)
        print(f"  - {f} ({size:,} bytes)")


def test_download(url: str, email: str, save_pdf: bool = False) -> bool:
    """
    Test the download endpoint.

    Returns True if successful, False otherwise.
    """
    print_header(f"Testing DocSend Download")
    print_info(f"URL: {url}")
    print_info(f"Email: {email}")
    print_info(f"Timestamp: {datetime.now().isoformat()}")

    # Check server health first
    print_info("Checking server health...")
    if not check_server_health():
        print_error("Server is not running! Start it with:")
        print("  DEBUG=true DEBUG_SCREENSHOTS=true uvicorn app.main:app --reload")
        return False
    print_success("Server is healthy")

    # Make the download request
    print_info("Making download request...")
    start_time = time.time()

    try:
        response = httpx.post(
            API_ENDPOINT,
            json={"url": url, "email": email},
            timeout=120,  # 2 minute timeout
        )
        elapsed = time.time() - start_time
        print_info(f"Request completed in {elapsed:.2f}s")
        print_info(f"Status code: {response.status_code}")

        # Check response
        if response.status_code == 200:
            content_type = response.headers.get("content-type", "")

            if "application/pdf" in content_type:
                pdf_size = len(response.content)
                print_success(f"PDF received! Size: {pdf_size:,} bytes")

                if save_pdf:
                    pdf_filename = f"docsend_test_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
                    with open(pdf_filename, "wb") as f:
                        f.write(response.content)
                    print_success(f"PDF saved to: {pdf_filename}")

                return True
            else:
                # Might be JSON response (awaiting passcode)
                try:
                    data = response.json()
                    print_warning(f"Got JSON response instead of PDF:")
                    print(json.dumps(data, indent=2))

                    if data.get("status") == "awaiting_passcode":
                        print_warning("Document requires passcode authentication")
                        print_info(f"Session ID: {data.get('session_id')}")
                        return False
                except json.JSONDecodeError:
                    print_error(f"Unexpected content type: {content_type}")
                    print(response.text[:500])
                    return False
        else:
            print_error(f"Request failed with status {response.status_code}")
            try:
                error_data = response.json()
                print(json.dumps(error_data, indent=2))
            except json.JSONDecodeError:
                print(response.text[:500])
            return False

    except httpx.TimeoutException:
        print_error("Request timed out after 120 seconds")
        return False
    except Exception as e:
        print_error(f"Request failed with exception: {e}")
        return False
    finally:
        # Show debug files
        print_info("\nChecking debug output...")
        latest_dir = get_latest_debug_dir()
        list_debug_files(latest_dir)


def run_test_loop(url: str, email: str, max_attempts: int = 1, delay: int = 5):
    """Run the test in a loop until success or max attempts reached."""
    for attempt in range(1, max_attempts + 1):
        print_header(f"Attempt {attempt}/{max_attempts}")

        success = test_download(url, email, save_pdf=True)

        if success:
            print_header("TEST PASSED!")
            return True

        if attempt < max_attempts:
            print_warning(f"Test failed. Retrying in {delay} seconds...")
            print_info("(Make code changes now if needed, server will auto-reload)")
            time.sleep(delay)

    print_header("TEST FAILED - All attempts exhausted")
    return False


def main():
    parser = argparse.ArgumentParser(description="Integration test for DocSend PDF Downloader")
    parser.add_argument("--url", default=DEFAULT_URL, help="DocSend URL to test")
    parser.add_argument("--email", default=DEFAULT_EMAIL, help="Email for authentication")
    parser.add_argument("--attempts", type=int, default=1, help="Number of attempts")
    parser.add_argument("--delay", type=int, default=5, help="Delay between attempts in seconds")
    parser.add_argument("--loop", action="store_true", help="Run in continuous loop mode")

    args = parser.parse_args()

    if args.loop:
        print_info("Running in continuous loop mode. Press Ctrl+C to stop.")
        attempt = 0
        while True:
            attempt += 1
            try:
                print_header(f"Loop iteration {attempt}")
                success = test_download(args.url, args.email, save_pdf=True)
                if success:
                    print_header("TEST PASSED!")
                    break
                print_warning(f"Test failed. Waiting {args.delay} seconds before retry...")
                print_info("Make your code changes now - server will auto-reload")
                time.sleep(args.delay)
            except KeyboardInterrupt:
                print("\n\nStopped by user")
                break
    else:
        success = run_test_loop(args.url, args.email, args.attempts, args.delay)
        sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()

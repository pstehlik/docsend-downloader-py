"""API routes for DocSend PDF downloader."""

import io

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.api.schemas import AuthenticationResponse, DownloadRequest
from app.exceptions.errors import (
    AccessDeniedError,
    DocumentNotFoundError,
    InvalidPasscodeError,
    PDFGenerationError,
    SessionExpiredError,
    SlideExtractionError,
)

router = APIRouter()


@router.post("/download")
async def download_docsend(request: Request, body: DownloadRequest):
    """
    Download a DocSend document as PDF.

    Two-phase authentication flow:

    Phase 1 (no passcode):
        POST with url and email only.
        Returns session_id and triggers passcode email.

    Phase 2 (with passcode):
        POST with url, email, passcode, and session_id.
        Returns PDF binary.
    """
    scraper = request.app.state.scraper

    try:
        if body.passcode and body.session_id:
            # Phase 2: Complete download with passcode
            pdf_bytes = await scraper.complete_with_passcode(
                body.session_id, body.passcode
            )
            return StreamingResponse(
                io.BytesIO(pdf_bytes),
                media_type="application/pdf",
                headers={
                    "Content-Disposition": "attachment; filename=docsend_deck.pdf"
                },
            )

        else:
            # Phase 1: Initiate authentication
            result = await scraper.initiate_authentication(str(body.url), body.email)

            # Check if document was accessible without passcode
            if result.startswith("DIRECT:"):
                # Extract PDF bytes from hex
                pdf_bytes = bytes.fromhex(result[7:])
                return StreamingResponse(
                    io.BytesIO(pdf_bytes),
                    media_type="application/pdf",
                    headers={
                        "Content-Disposition": "attachment; filename=docsend_deck.pdf"
                    },
                )

            # Return session ID for passcode entry
            return AuthenticationResponse(
                status="awaiting_passcode",
                session_id=result,
                message="Passcode sent to your email. Please call again with passcode and session_id.",
            )

    except InvalidPasscodeError:
        raise HTTPException(status_code=401, detail="Invalid passcode")

    except SessionExpiredError as e:
        raise HTTPException(status_code=410, detail=str(e))

    except DocumentNotFoundError:
        raise HTTPException(status_code=404, detail="Document not found")

    except AccessDeniedError:
        raise HTTPException(status_code=403, detail="Access denied to document")

    except SlideExtractionError as e:
        raise HTTPException(status_code=422, detail=f"Failed to extract slides: {e}")

    except PDFGenerationError as e:
        raise HTTPException(status_code=500, detail=f"Failed to generate PDF: {e}")

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal error: {e}")

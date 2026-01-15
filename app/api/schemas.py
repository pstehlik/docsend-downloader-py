"""Pydantic schemas for API requests and responses."""

from typing import Optional

from pydantic import BaseModel, EmailStr, HttpUrl


class DownloadRequest(BaseModel):
    """Request to download a DocSend document as PDF."""

    url: HttpUrl
    email: EmailStr
    passcode: Optional[str] = None
    session_id: Optional[str] = None


class AuthenticationResponse(BaseModel):
    """Response when authentication is initiated (awaiting passcode)."""

    status: str  # "awaiting_passcode"
    session_id: str
    message: str


class ErrorResponse(BaseModel):
    """Error response schema."""

    detail: str
    error_code: Optional[str] = None

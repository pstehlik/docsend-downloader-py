"""Custom exceptions for DocSend downloader."""


class DocSendError(Exception):
    """Base exception for DocSend operations."""

    pass


class AuthenticationError(DocSendError):
    """Raised when authentication fails."""

    pass


class PasscodeRequiredError(DocSendError):
    """Raised when passcode is needed but not provided."""

    def __init__(self, session_id: str):
        self.session_id = session_id
        super().__init__("Passcode required. Check your email.")


class InvalidPasscodeError(AuthenticationError):
    """Raised when passcode is invalid."""

    pass


class SessionExpiredError(DocSendError):
    """Raised when browser session has expired."""

    pass


class SlideExtractionError(DocSendError):
    """Raised when slide metadata cannot be extracted."""

    pass


class PDFGenerationError(DocSendError):
    """Raised when PDF generation fails."""

    pass


class DocumentNotFoundError(DocSendError):
    """Raised when DocSend document doesn't exist."""

    pass


class AccessDeniedError(DocSendError):
    """Raised when document is not shared or access is restricted."""

    pass

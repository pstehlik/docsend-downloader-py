"""PDF generator using ReportLab."""

from io import BytesIO
from typing import Callable, Optional

import httpx
from PIL import Image
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app.config import settings
from app.exceptions.errors import PDFGenerationError


class PDFGenerator:
    """Generates PDFs from slide images."""

    # A4 landscape dimensions in points (1 point = 1/72 inch)
    # A4 is 210mm × 297mm, landscape is 297mm × 210mm
    PAGE_WIDTH, PAGE_HEIGHT = landscape(A4)  # ~841 × 595 points

    async def generate_pdf(
        self,
        image_urls: list[str],
        on_progress: Optional[Callable[[int, int], None]] = None,
    ) -> bytes:
        """
        Generate PDF from list of image URLs.

        Args:
            image_urls: List of image URLs to include in PDF
            on_progress: Optional callback for progress updates (current, total)

        Returns:
            PDF as bytes
        """
        if not image_urls:
            raise PDFGenerationError("No images provided")

        buffer = BytesIO()
        c = canvas.Canvas(buffer, pagesize=landscape(A4))

        async with httpx.AsyncClient(
            timeout=settings.image_download_timeout_seconds
        ) as client:
            for i, url in enumerate(image_urls):
                if on_progress:
                    on_progress(i + 1, len(image_urls))

                try:
                    # Download image
                    image_data = await self._download_image(client, url)

                    # Add to PDF
                    self._add_image_to_page(c, image_data)

                    # New page for each slide (except last)
                    if i < len(image_urls) - 1:
                        c.showPage()

                except Exception as e:
                    raise PDFGenerationError(f"Failed to process slide {i + 1}: {e}")

        c.save()
        buffer.seek(0)
        return buffer.read()

    async def _download_image(
        self, client: httpx.AsyncClient, url: str
    ) -> BytesIO:
        """Download image from URL and return as BytesIO."""
        response = await client.get(url)
        response.raise_for_status()
        return BytesIO(response.content)

    def _add_image_to_page(self, c: canvas.Canvas, image_data: BytesIO) -> None:
        """
        Add image to current page, centered and scaled to fit.

        Mirrors JS logic from GeneratePDF_jsPDF.js lines 69-96:
        - Landscape A4 (297mm × 210mm)
        - Scale to fit while maintaining aspect ratio
        - Center image on page
        """
        # Open image to get dimensions
        image_data.seek(0)
        img = Image.open(image_data)
        img_width, img_height = img.size

        # Calculate scaling to fit page while maintaining aspect ratio
        img_aspect = img_width / img_height
        page_aspect = self.PAGE_WIDTH / self.PAGE_HEIGHT

        if img_aspect > page_aspect:
            # Image is wider relative to page - fit to width
            width = self.PAGE_WIDTH
            height = self.PAGE_WIDTH / img_aspect
        else:
            # Image is taller relative to page - fit to height
            height = self.PAGE_HEIGHT
            width = self.PAGE_HEIGHT * img_aspect

        # Center on page
        x = (self.PAGE_WIDTH - width) / 2
        y = (self.PAGE_HEIGHT - height) / 2

        # Draw image
        image_data.seek(0)
        c.drawImage(
            ImageReader(image_data),
            x,
            y,
            width,
            height,
            preserveAspectRatio=True,
        )

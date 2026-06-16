"""
Google Cloud Document AI — replaces AWS Textract for OCR.
Document AI is more accurate than Textract for structured medical documents
because it understands document layout, tables, and form fields natively.
"""
import logging
from google.cloud import documentai
from app.core.config import settings

logger = logging.getLogger(__name__)


def extract_text(file_bytes: bytes, mime_type: str) -> str:
    """
    Extract text from a PDF or image using Google Document AI.

    DATA FLOW:
      file_bytes (PDF/image) → Document AI API
      → Returns structured text with layout understanding
      → Tables are properly extracted (great for CBC reports)
      → Returns clean text string

    Document AI vs Textract for medical reports:
      ✅ Better table extraction (CBC parameter | value | range)
      ✅ Understands form fields
      ✅ Better accuracy on handwritten notes
      ✅ Native Google Cloud integration (no cross-cloud calls)
    """
    client = documentai.DocumentProcessorServiceClient()

    # Use the general Document OCR processor
    # For production: create a specialized processor in GCP Console
    # for medical documents at: cloud.google.com/document-ai
    name = f"projects/{settings.GCP_PROJECT_ID}/locations/us/processors/YOUR_PROCESSOR_ID"

    raw_doc = documentai.RawDocument(content=file_bytes, mime_type=mime_type)
    request = documentai.ProcessRequest(name=name, raw_document=raw_doc)

    try:
        result = client.process_document(request=request)
        text = result.document.text
        logger.info(f"Extracted {len(text)} characters via Document AI")
        return text
    except Exception as e:
        logger.error(f"Document AI failed: {e}. Falling back to basic extraction.")
        # Fallback: return empty string — report can still be processed by MedGemma image mode
        return ""


def extract_text_simple(file_bytes: bytes, mime_type: str) -> str:
    """
    Simplified extraction using Vertex AI Document Understanding.
    Use this if you haven't set up Document AI processor yet.
    Works for most standard lab reports.
    """
    try:
        import vertexai
        from vertexai.generative_models import GenerativeModel, Part
        vertexai.init(project=settings.GCP_PROJECT_ID, location=settings.GCP_REGION)

        model = GenerativeModel("gemini-1.5-flash")
        doc_part = Part.from_data(data=file_bytes, mime_type=mime_type)

        response = model.generate_content(
            [
                "Extract all text from this medical document. Return ONLY the raw text, no formatting.",
                doc_part,
            ]
        )
        return response.text
    except Exception as e:
        logger.error(f"Simple extraction failed: {e}")
        return ""

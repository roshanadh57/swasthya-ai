"""
Text Embeddings using Google text-embedding-004 (768 dimensions).

This model is specifically optimized for retrieval tasks.
It converts text chunks into 768-dimensional vectors
that capture semantic meaning for similarity search.
"""
import logging
from app.core.config import settings

logger = logging.getLogger(__name__)


def embed_text(text: str) -> list:
    """Convert text to 768-dim vector using Google text-embedding-004."""
    import vertexai
    from vertexai.language_models import TextEmbeddingModel
    vertexai.init(project=settings.GCP_PROJECT_ID, location=settings.GCP_REGION)
    model = TextEmbeddingModel.from_pretrained(settings.VERTEX_EMBEDDING_MODEL)
    embeddings = model.get_embeddings([text])
    return embeddings[0].values  # 768 floats


def chunk_text(text: str, chunk_size: int = 400, overlap: int = 40) -> list:
    """
    Split text into overlapping chunks for RAG indexing.
    chunk_size=400 words works well for lab report sections.
    overlap=40 ensures boundary sentences appear in both chunks.
    """
    words = text.split()
    chunks = []
    i = 0
    while i < len(words):
        chunk = " ".join(words[i: i + chunk_size])
        if len(chunk.strip()) > 20:
            chunks.append(chunk)
        i += chunk_size - overlap
    return chunks

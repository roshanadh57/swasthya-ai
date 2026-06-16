"""
Stores text chunks + embeddings for RAG.
Embeddings come from Google's text-embedding-004 model (768 dimensions).
MedGemma queries this to find relevant report sections before answering.
"""
from sqlalchemy import Column, String, DateTime, ForeignKey, Text, Integer
from sqlalchemy.dialects.postgresql import UUID
from pgvector.sqlalchemy import Vector
from app.core.database import Base
from datetime import datetime
import uuid

class VectorChunk(Base):
    __tablename__ = "vector_chunks"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    report_id = Column(UUID(as_uuid=True), ForeignKey("reports.id"), nullable=False, index=True)
    report_type = Column(String(50), nullable=True)    # for metadata filtering
    chunk_index = Column(Integer, nullable=False)
    chunk_text = Column(Text, nullable=False)
    embedding = Column(Vector(768), nullable=True)     # text-embedding-004 = 768 dims
    created_at = Column(DateTime, default=datetime.utcnow)

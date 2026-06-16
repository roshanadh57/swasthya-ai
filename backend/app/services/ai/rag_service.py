"""
RAG Service — Retrieval Augmented Generation using pgvector.

EMBEDDINGS: Google text-embedding-004 (768 dimensions)
VECTOR DB:  PostgreSQL + pgvector
LLM:        MedGemma 27B (via Vertex AI)

═══════════════════════════════════════════════════════════════
FULL DATA FLOW
═══════════════════════════════════════════════════════════════

INDEXING (after each upload):
  extracted_text
    → chunk_text() → ["Hemoglobin: 9.2 g/dL...", "WBC: 6500..."]
    → For each chunk: embed_text() → text-embedding-004
      → [0.12, -0.45, ...] (768 float vector)
    → INSERT INTO vector_chunks (user_id, report_id, report_type, chunk_text, embedding)

QUERYING:
  question: "Is my hemoglobin normal?"
    → embed_text(question) → question_vector (768 floats)
    → SELECT chunk_text FROM vector_chunks
      WHERE user_id = 'patient-uuid'           ← HIPAA isolation
      AND report_type = 'cbc'                  ← optional filter
      ORDER BY embedding <=> question_vector   ← cosine similarity
      LIMIT 5
    → top_5_chunks passed to answer_medical_question()
    → MedGemma 27B generates grounded answer

WHY pgvector NOT Vertex AI Vector Search:
  - pgvector sits in your existing PostgreSQL DB (already set up)
  - No extra managed service to pay for
  - For Phase 1 scale this is more than sufficient
  - Easy to migrate later if needed
═══════════════════════════════════════════════════════════════
"""
import logging
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from app.models.vector_chunk import VectorChunk
from app.services.ai.embeddings_service import embed_text, chunk_text
from app.services.gcp.medgemma_service import answer_medical_question
import uuid

logger = logging.getLogger(__name__)


async def index_report(
    db: AsyncSession,
    user_id: str,
    report_id: str,
    report_type: str,
    extracted_text: str,
) -> int:
    """
    Index report for RAG: chunk → embed (Google text-embedding-004) → pgvector.
    Returns number of chunks stored.
    """
    if not extracted_text or len(extracted_text.strip()) < 30:
        logger.warning(f"Report {report_id} has too little text to index")
        return 0

    chunks = chunk_text(extracted_text)
    stored = 0

    for i, chunk in enumerate(chunks):
        try:
            vector = embed_text(chunk)
            db.add(VectorChunk(
                user_id=uuid.UUID(user_id),
                report_id=uuid.UUID(report_id),
                report_type=report_type,
                chunk_index=i,
                chunk_text=chunk,
                embedding=vector,
            ))
            stored += 1
        except Exception as e:
            logger.error(f"Chunk {i} embedding failed: {e}")

    await db.flush()
    logger.info(f"Indexed {stored} chunks for report {report_id}")
    return stored


async def query_rag(
    db: AsyncSession,
    user_id: str,
    question: str,
    patient_name: str = "the patient",
    report_type: str = None,
    language: str = "english",
    top_k: int = 5,
) -> dict:
    """
    RAG query: embed question → pgvector search → MedGemma answer.

    Returns {"answer": str, "chunks_used": int, "sources": list}
    """
    # Step 1: Embed the question
    try:
        question_vector = embed_text(question)
    except Exception as e:
        logger.error(f"Question embedding failed: {e}")
        return {"answer": "Unable to process question. Please try again.", "chunks_used": 0, "sources": []}

    # Step 2: Build SQL with optional report_type filter
    # user_id filter = HIPAA data isolation (patient only sees their own data)
    if report_type:
        sql = text("""
            SELECT chunk_text, report_type
            FROM vector_chunks
            WHERE user_id = :uid AND report_type = :rtype
            ORDER BY embedding <=> CAST(:qvec AS vector)
            LIMIT :k
        """)
        params = {"uid": user_id, "rtype": report_type, "qvec": str(question_vector), "k": top_k}
    else:
        sql = text("""
            SELECT chunk_text, report_type
            FROM vector_chunks
            WHERE user_id = :uid
            ORDER BY embedding <=> CAST(:qvec AS vector)
            LIMIT :k
        """)
        params = {"uid": user_id, "qvec": str(question_vector), "k": top_k}

    # Step 3: Vector similarity search
    try:
        result = await db.execute(sql, params)
        rows = result.fetchall()
        chunks = [r[0] for r in rows]
        sources = list(set(r[1] for r in rows if r[1]))
    except Exception as e:
        logger.error(f"pgvector search failed: {e}")
        return {"answer": "Unable to search health records right now.", "chunks_used": 0, "sources": []}

    if not chunks:
        return {
            "answer": "I couldn't find relevant information in your uploaded reports. Please upload your reports first.",
            "chunks_used": 0,
            "sources": [],
        }

    # Step 4: MedGemma 27B generates answer using retrieved chunks
    answer = answer_medical_question(
        question=question,
        context_chunks=chunks,
        patient_name=patient_name,
        report_type=report_type,
        language=language,
    )

    return {"answer": answer, "chunks_used": len(chunks), "sources": sources}

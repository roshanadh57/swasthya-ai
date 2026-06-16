import asyncio, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.core.database import engine, Base
from sqlalchemy import text
import app.models  # register all models

async def create():
    print("Setting up Swasthya AI MedGemma database...")
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)
        # 768 dimensions for text-embedding-004
        await conn.execute(text("""
            CREATE INDEX IF NOT EXISTS idx_vector_embedding
            ON vector_chunks USING ivfflat (embedding vector_cosine_ops)
            WITH (lists = 100)
        """))
    print("✅ Database ready!")
    print("Tables:", list(Base.metadata.tables.keys()))
    print("pgvector index created (768 dims for text-embedding-004)")

if __name__ == "__main__":
    asyncio.run(create())

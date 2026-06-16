from pydantic_settings import BaseSettings
from functools import lru_cache

class Settings(BaseSettings):
    APP_ENV: str = "development"
    APP_NAME: str = "SwasthyaAI"
    SECRET_KEY: str = "dev-key"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    DATABASE_URL: str = "postgresql+asyncpg://postgres:password@localhost:5432/swasthya_db"
    GCP_PROJECT_ID: str = ""
    GCP_REGION: str = "asia-south1"
    GOOGLE_APPLICATION_CREDENTIALS: str = "./gcp-service-account.json"
    GCS_BUCKET_REPORTS: str = "swasthya-ai-reports"
    GCS_BUCKET_PROFILES: str = "swasthya-ai-profiles"
    MEDGEMMA_TEXT_MODEL: str = "google/medgemma-27b-text-it"
    MEDGEMMA_MULTIMODAL_MODEL: str = "google/medgemma-4b-it"
    MEDGEMMA_TEXT_ENDPOINT_ID: str = ""
    MEDGEMMA_MULTIMODAL_ENDPOINT_ID: str = ""
    VERTEX_EMBEDDING_MODEL: str = "text-embedding-004"
    FIREBASE_CREDENTIALS_PATH: str = "./firebase-credentials.json"
    ALLOWED_ORIGINS: str = "http://localhost:8081"

    class Config:
        env_file = ".env"
        extra = "ignore"

@lru_cache()
def get_settings(): return Settings()
settings = get_settings()

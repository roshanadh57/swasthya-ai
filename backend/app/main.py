from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.api.v1 import router as api_v1_router
from app.middleware.audit_log import AuditLogMiddleware

app = FastAPI(title="Swasthya AI — MedGemma Edition", version="2.0.0",
              docs_url="/api/docs" if settings.APP_ENV != "production" else None)

app.add_middleware(CORSMiddleware, allow_origins=settings.ALLOWED_ORIGINS.split(","),
                   allow_credentials=True, allow_methods=["GET","POST","PUT","DELETE"],
                   allow_headers=["Authorization","Content-Type"])

app.add_middleware(AuditLogMiddleware)
app.include_router(api_v1_router, prefix="/api/v1")

@app.get("/health")
async def health(): return {"status":"ok","model":"MedGemma","app":settings.APP_NAME}

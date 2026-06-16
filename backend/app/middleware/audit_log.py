from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
import logging, time

logger = logging.getLogger("swasthya.audit")

class AuditLogMiddleware(BaseHTTPMiddleware):
    SKIP = {"/health", "/api/docs", "/openapi.json"}
    async def dispatch(self, request: Request, call_next):
        if request.url.path in self.SKIP:
            return await call_next(request)
        start = time.time()
        response = await call_next(request)
        logger.info(f"{request.method} {request.url.path} | IP={request.client.host if request.client else '?'} | Status={response.status_code} | {round((time.time()-start)*1000)}ms")
        return response

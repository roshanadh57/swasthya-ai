from fastapi import APIRouter
from app.api.v1.endpoints import auth, users, reports, alerts, notifications

router = APIRouter()
router.include_router(auth.router, prefix="/auth", tags=["Auth"])
router.include_router(users.router, prefix="/users", tags=["Users"])
router.include_router(reports.router, prefix="/reports", tags=["Reports"])
router.include_router(alerts.router, prefix="/alerts", tags=["Alerts"])
router.include_router(notifications.router, prefix="/notifications", tags=["Notifications"])

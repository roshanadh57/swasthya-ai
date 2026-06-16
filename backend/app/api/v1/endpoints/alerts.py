from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from app.core.database import get_db
from app.api.v1.dependencies.auth import get_current_user
from app.models.user import User
from app.models.alert import Alert

router = APIRouter()

@router.get("/")
async def get_alerts(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    result = await db.execute(select(Alert).where(Alert.user_id == current_user.id).order_by(Alert.created_at.desc()).limit(50))
    return [{"id":str(a.id),"report_id":str(a.report_id),"parameter":a.parameter_name,
             "value":a.parameter_value,"normal_range":a.normal_range,"severity":a.severity,
             "message":a.message,"is_read":a.is_read,"created_at":a.created_at.isoformat()} for a in result.scalars().all()]

@router.put("/{alert_id}/read")
async def mark_read(alert_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    await db.execute(update(Alert).where(Alert.id == alert_id, Alert.user_id == current_user.id).values(is_read=True))
    return {"message": "Marked as read"}

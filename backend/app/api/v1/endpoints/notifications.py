from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from app.core.database import get_db
from app.api.v1.dependencies.auth import get_current_user
from app.models.user import User
from app.models.notification import Notification

router = APIRouter()

@router.get("/")
async def get_notifications(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    result = await db.execute(select(Notification).where(Notification.user_id == current_user.id).order_by(Notification.created_at.desc()).limit(30))
    return [{"id":str(n.id),"title":n.title,"body":n.body,"type":n.type,"is_read":n.is_read,"created_at":n.created_at.isoformat()} for n in result.scalars().all()]

@router.put("/read-all")
async def read_all(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    await db.execute(update(Notification).where(Notification.user_id == current_user.id, Notification.is_read == False).values(is_read=True))
    return {"message": "All read"}

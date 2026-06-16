from fastapi import APIRouter, Depends
from app.api.v1.dependencies.auth import get_current_user
from app.models.user import User
from app.core.database import get_db
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from typing import Optional

router = APIRouter()

class FCMTokenRequest(BaseModel):
    fcm_token: str

@router.get("/me")
async def get_profile(current_user: User = Depends(get_current_user)):
    return {"id":str(current_user.id),"full_name":current_user.full_name,
            "email":current_user.email,"phone":current_user.phone,
            "blood_group":current_user.blood_group,"gender":current_user.gender}

@router.post("/fcm-token")
async def update_fcm(req: FCMTokenRequest, db: AsyncSession = Depends(get_db),
                     current_user: User = Depends(get_current_user)):
    current_user.fcm_token = req.fcm_token
    await db.flush()
    return {"message": "FCM token updated"}

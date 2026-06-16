"""
Reports Endpoint — MedGemma Full Stack.

═══════════════════════════════════════════════════════════════
COMPLETE UPLOAD DATA FLOW (with MedGemma)
═══════════════════════════════════════════════════════════════

TEXT REPORT (CBC, Lipid, etc.):
  Patient uploads cbc.pdf
    1. Validate file (type, size)
    2. gcs_service.upload_report() → GCS (encrypted)
    3. documentai_service.extract_text() → raw text
    4. rule_engine.parse_lab_values() → {hemoglobin:9.2, wbc:6500}
    5. rule_engine.run_rules() → [ALERT: hemoglobin low]
    6. Save Alert rows → PostgreSQL
    7. push_service.send_health_alert() → Firebase → phone
    8. medgemma_service.generate_report_summary()
       MedGemma 27B reads the full extracted text
       → "Your CBC shows: WARNING: Hemoglobin 9.2 g/dL (below 13.0-17.5)..."
    9. rag_service.index_report()
       → chunk text → text-embedding-004 → pgvector
   10. status = "processed"

IMAGE REPORT (X-Ray, MRI):
  Patient uploads chest_xray.jpg
    1. Validate (image type)
    2. gcs_service.upload_report() → GCS
    3. medgemma_service.analyze_medical_image()
       MedGemma 4B reads the ACTUAL IMAGE pixels directly
       → Returns: findings, severity, recommendations
       [No OCR needed — model sees the visual content]
    4. Save findings as ai_summary + medgemma_analysis
    5. status = "processed"

Q&A FLOW:
  Patient asks "Is my hemoglobin normal?"
    1. embed question → text-embedding-004
    2. pgvector search (WHERE user_id=X AND report_type='cbc')
    3. Top 5 chunks → MedGemma 27B context
    4. MedGemma answers using ONLY patient's report data
═══════════════════════════════════════════════════════════════
"""
from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.core.database import get_db
from app.api.v1.dependencies.auth import get_current_user
from app.models.user import User
from app.models.report import Report, ReportType
from app.models.alert import Alert, AlertSeverity
from app.models.notification import Notification, NotificationType
from app.services.gcp.gcs_service import upload_report, get_signed_url, delete_report
from app.services.gcp.documentai_service import extract_text_simple
from app.services.gcp.medgemma_service import generate_report_summary, analyze_medical_image
from app.services.ai.rule_engine import run_rules, parse_lab_values
from app.services.ai.rag_service import index_report, query_rag
from app.services.notifications.push_service import send_health_alert, send_report_ready
import logging, uuid
from datetime import datetime

logger = logging.getLogger(__name__)
router = APIRouter()

ALLOWED_TYPES = {"application/pdf","image/jpeg","image/png","image/jpg"}
IMAGE_TYPES = {"image/jpeg","image/png","image/jpg"}
TEXT_REPORT_TYPES = {"cbc","lipid","liver_function","kidney_function","thyroid","urine","ecg","other"}
IMAGE_REPORT_TYPES = {"xray","mri","ct_scan"}
MAX_SIZE = 20 * 1024 * 1024  # 20MB


@router.post("/upload", status_code=201)
async def upload_report_endpoint(
    file: UploadFile = File(...),
    report_type: str = Form(...),
    report_name: str = Form(...),
    report_date: str = Form(None),
    lab_name: str = Form(None),
    doctor_name: str = Form(None),
    language: str = Form("english"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(400, "Only PDF, JPEG, PNG supported.")
    file_bytes = await file.read()
    if len(file_bytes) > MAX_SIZE:
        raise HTTPException(400, "File too large. Max 20MB.")

    # Upload to GCS
    gcs_info = upload_report(file_bytes, str(current_user.id), file.filename, file.content_type)

    # Save report record
    report = Report(
        user_id=current_user.id,
        report_type=ReportType(report_type),
        report_name=report_name,
        lab_name=lab_name,
        doctor_name=doctor_name,
        report_date=datetime.fromisoformat(report_date) if report_date else None,
        gcs_uri=gcs_info["gcs_uri"],
        gcs_bucket=gcs_info["bucket"],
        file_type=file.content_type.split("/")[-1],
        file_size_bytes=str(len(file_bytes)),
        status="processing",
    )
    db.add(report)
    await db.flush()
    alert_count = 0

    try:
        is_image_report = report_type in IMAGE_REPORT_TYPES and file.content_type in IMAGE_TYPES

        if is_image_report:
            # ── IMAGE PATH: MedGemma 4B reads image directly ──
            image_result = analyze_medical_image(
                image_bytes=file_bytes,
                image_mime_type=file.content_type,
                report_type=report_type,
                patient_name=current_user.full_name,
                language=language,
            )
            report.ai_summary = image_result["findings"]
            report.medgemma_analysis = image_result

            # Flag severe findings as alerts
            if image_result["severity"] in ("severe","moderate"):
                db.add(Alert(
                    report_id=report.id, user_id=current_user.id,
                    parameter_name=f"{report_type.upper()} Findings",
                    parameter_value=image_result["severity"],
                    normal_range="radiologist review required",
                    severity=AlertSeverity.moderate if image_result["severity"]=="moderate" else AlertSeverity.high,
                    message=f"MedGemma detected {image_result['severity']} findings in your {report_type}.",
                ))
                alert_count = 1
                if current_user.fcm_token:
                    send_health_alert(current_user.fcm_token, report_type,
                                      image_result["severity"],
                                      f"MedGemma detected {image_result['severity']} findings in your {report_type}.",
                                      str(report.id))

        else:
            # ── TEXT PATH: OCR → rules → MedGemma 27B → RAG index ──
            extracted_text = extract_text_simple(file_bytes, file.content_type)
            report.extracted_text = extracted_text

            # Rule engine checks
            parsed = parse_lab_values(extracted_text)
            report.parsed_values = {k: str(v) for k,v in parsed.items()}
            gender = current_user.gender.value if current_user.gender else "male"
            flags = run_rules(parsed, gender=gender)
            report.alert_flags = flags

            for flag in flags:
                db.add(Alert(
                    report_id=report.id, user_id=current_user.id,
                    parameter_name=flag["display_name"],
                    parameter_value=str(flag["value"]),
                    normal_range=flag["normal_range"],
                    severity=AlertSeverity(flag["severity"]),
                    message=flag["message"],
                ))
                alert_count += 1
                if current_user.fcm_token:
                    send_health_alert(current_user.fcm_token, flag["parameter"],
                                      flag["severity"], flag["message"], str(report.id))

            # MedGemma 27B — plain language summary
            summary = generate_report_summary(
                extracted_text=extracted_text,
                report_type=report_type,
                patient_name=current_user.full_name,
                language=language,
            )
            report.ai_summary = summary

            # Index for RAG (chunk → embed → pgvector)
            await index_report(db, str(current_user.id), str(report.id), report_type, extracted_text)

        report.status = "processed"

        if current_user.fcm_token:
            send_report_ready(current_user.fcm_token, report_name)

        db.add(Notification(
            user_id=current_user.id,
            title="Report Analyzed by MedGemma ✅",
            body=f"{report_name}: {alert_count} alert(s) found." if alert_count else f"{report_name}: All values look normal.",
            type=NotificationType.info,
        ))

    except Exception as e:
        logger.error(f"Processing error: {e}", exc_info=True)
        report.status = "failed"

    return {
        "report_id": str(report.id),
        "status": report.status,
        "alerts_found": alert_count,
        "has_summary": bool(report.ai_summary),
        "model_used": "medgemma-4b-multimodal" if report_type in IMAGE_REPORT_TYPES else "medgemma-27b-text",
    }


@router.get("/")
async def list_reports(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    result = await db.execute(select(Report).where(Report.user_id == current_user.id).order_by(Report.created_at.desc()))
    return [{"id":str(r.id),"report_name":r.report_name,"report_type":r.report_type,
             "lab_name":r.lab_name,"status":r.status,
             "alert_count":len(r.alert_flags) if r.alert_flags else 0,
             "has_critical":any(a["severity"]=="critical" for a in (r.alert_flags or [])),
             "created_at":r.created_at.isoformat()} for r in result.scalars().all()]


@router.get("/{report_id}")
async def get_report(report_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    result = await db.execute(select(Report).where(Report.id == report_id, Report.user_id == current_user.id))
    r = result.scalar_one_or_none()
    if not r: raise HTTPException(404, "Report not found")
    return {"id":str(r.id),"report_name":r.report_name,"report_type":r.report_type,
            "lab_name":r.lab_name,"doctor_name":r.doctor_name,"status":r.status,
            "ai_summary":r.ai_summary,"medgemma_analysis":r.medgemma_analysis,
            "alert_flags":r.alert_flags or [],"parsed_values":r.parsed_values or {},
            "created_at":r.created_at.isoformat()}


@router.get("/{report_id}/download")
async def download_report(report_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    result = await db.execute(select(Report).where(Report.id == report_id, Report.user_id == current_user.id))
    r = result.scalar_one_or_none()
    if not r: raise HTTPException(404, "Not found")
    blob_name = r.gcs_uri.replace(f"gs://{r.gcs_bucket}/","")
    url = get_signed_url(r.gcs_bucket, blob_name)
    return {"download_url": url, "expires_in_minutes": 60}


@router.post("/{report_id}/ask")
async def ask_about_report(
    report_id: str, question: str, language: str = "english",
    db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user),
):
    """Ask MedGemma a question about a specific report using RAG."""
    result = await db.execute(select(Report).where(Report.id == report_id, Report.user_id == current_user.id))
    report = result.scalar_one_or_none()
    if not report: raise HTTPException(404, "Report not found")

    rag_result = await query_rag(
        db=db, user_id=str(current_user.id), question=question,
        patient_name=current_user.full_name,
        report_type=report.report_type.value if report.report_type else None,
        language=language,
    )
    return {"question":question,"answer":rag_result["answer"],
            "chunks_used":rag_result["chunks_used"],"model":"medgemma-27b-text"}


@router.post("/ask-all")
async def ask_all_reports(
    question: str, language: str = "english", report_type: str = None,
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    """Ask MedGemma across ALL patient reports (trend analysis)."""
    rag_result = await query_rag(
        db=db, user_id=str(current_user.id), question=question,
        patient_name=current_user.full_name, report_type=report_type,
        language=language, top_k=8,
    )
    return {"question":question,"answer":rag_result["answer"],
            "sources":rag_result["sources"],"model":"medgemma-27b-text"}


@router.delete("/{report_id}")
async def delete_report_endpoint(report_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    result = await db.execute(select(Report).where(Report.id == report_id, Report.user_id == current_user.id))
    r = result.scalar_one_or_none()
    if not r: raise HTTPException(404, "Not found")
    blob_name = r.gcs_uri.replace(f"gs://{r.gcs_bucket}/","")
    delete_report(r.gcs_bucket, blob_name)
    await db.delete(r)
    return {"message": "Report deleted"}

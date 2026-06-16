from sqlalchemy import Column, String, DateTime, ForeignKey, Text, Enum, JSON, Boolean
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.core.database import Base
from datetime import datetime
import uuid, enum

class ReportType(str, enum.Enum):
    cbc="cbc"; xray="xray"; mri="mri"; ct_scan="ct_scan"
    urine="urine"; lipid="lipid"; liver_function="liver_function"
    kidney_function="kidney_function"; thyroid="thyroid"; ecg="ecg"; other="other"

class Report(Base):
    __tablename__ = "reports"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    report_type = Column(Enum(ReportType), nullable=False)
    report_name = Column(String(255), nullable=False)
    report_date = Column(DateTime, nullable=True)
    lab_name = Column(String(255), nullable=True)
    doctor_name = Column(String(255), nullable=True)
    # GCS paths
    gcs_uri = Column(String(500), nullable=False)       # gs://bucket/path
    gcs_bucket = Column(String(255), nullable=False)
    file_type = Column(String(20), nullable=False)
    file_size_bytes = Column(String(20), nullable=True)
    # AI outputs
    extracted_text = Column(Text, nullable=True)        # from Document AI
    parsed_values = Column(JSON, nullable=True)         # structured lab values
    ai_summary = Column(Text, nullable=True)            # MedGemma plain summary
    alert_flags = Column(JSON, nullable=True)           # rule engine alerts
    medgemma_analysis = Column(JSON, nullable=True)     # full MedGemma analysis
    status = Column(String(20), default="processing")
    created_at = Column(DateTime, default=datetime.utcnow)
    user = relationship("User", back_populates="reports")
    alerts = relationship("Alert", back_populates="report")

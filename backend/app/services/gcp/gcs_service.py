"""
Google Cloud Storage Service — replaces AWS S3.
Stores patient reports securely on GCS with CMEK encryption.
"""
import uuid, logging
from google.cloud import storage
from app.core.config import settings

logger = logging.getLogger(__name__)

def _client():
    return storage.Client(project=settings.GCP_PROJECT_ID)

def upload_report(file_bytes: bytes, user_id: str, filename: str, content_type: str) -> dict:
    """Upload report to GCS. Returns gcs_uri and bucket."""
    file_id = str(uuid.uuid4())
    blob_name = f"reports/{user_id}/{file_id}/{filename}"
    client = _client()
    bucket = client.bucket(settings.GCS_BUCKET_REPORTS)
    blob = bucket.blob(blob_name)
    blob.metadata = {"user_id": user_id}
    blob.upload_from_string(file_bytes, content_type=content_type)
    gcs_uri = f"gs://{settings.GCS_BUCKET_REPORTS}/{blob_name}"
    logger.info(f"Uploaded: {gcs_uri}")
    return {"gcs_uri": gcs_uri, "blob_name": blob_name, "bucket": settings.GCS_BUCKET_REPORTS}

def get_signed_url(bucket_name: str, blob_name: str, expiry_minutes: int = 60) -> str:
    """Generate time-limited signed URL for patient to view report."""
    from datetime import timedelta
    client = _client()
    bucket = client.bucket(bucket_name)
    blob = bucket.blob(blob_name)
    return blob.generate_signed_url(expiration=timedelta(minutes=expiry_minutes), method="GET")

def delete_report(bucket_name: str, blob_name: str):
    client = _client()
    client.bucket(bucket_name).blob(blob_name).delete()
    logger.info(f"Deleted: {blob_name}")

def download_bytes(bucket_name: str, blob_name: str) -> bytes:
    """Download file bytes from GCS (used for image analysis)."""
    client = _client()
    return client.bucket(bucket_name).blob(blob_name).download_as_bytes()

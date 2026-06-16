# Swasthya AI — MedGemma Full Setup Guide

---

## ARCHITECTURE OVERVIEW

```
Mobile App (React Native + Expo)
        ↓ HTTPS
FastAPI Backend (Python)
        ↓
┌───────────────────────────────────────────────┐
│           Google Cloud Platform               │
│                                               │
│  GCS Buckets    → report file storage         │
│  Document AI    → OCR text extraction         │
│  Vertex AI      → MedGemma 27B (text Q&A)    │
│                   MedGemma 4B  (image scan)   │
│  text-embedding-004 → RAG embeddings          │
│                                               │
└───────────────────────────────────────────────┘
        ↓
PostgreSQL + pgvector
  → patient data + vector chunks for RAG

Firebase → push notifications
```

---

## PART 1 — Google Cloud Project Setup

### Step 1 — Create GCP Project

1. Go to https://console.cloud.google.com
2. Click top dropdown → "New Project"
3. Name: `swasthya-ai-prod`
4. Click Create → wait 30 seconds
5. Copy your **Project ID** (e.g. `swasthya-ai-prod-123456`)
   Paste into .env as: `GCP_PROJECT_ID=swasthya-ai-prod-123456`

### Step 2 — Enable Required APIs

Go to https://console.cloud.google.com/apis/library
Search and enable each of these (click Enable):

  - ✅ Vertex AI API
  - ✅ Cloud Storage API
  - ✅ Cloud Document AI API
  - ✅ IAM API

Or run in Cloud Shell (faster):
```bash
gcloud services enable \
  aiplatform.googleapis.com \
  storage.googleapis.com \
  documentai.googleapis.com \
  iam.googleapis.com
```

### Step 3 — Create Service Account

A service account = your backend's identity to use GCP services.

1. IAM & Admin → Service Accounts → Create Service Account
2. Name: `swasthya-ai-backend`
3. Description: `Backend service account for Swasthya AI`
4. Click Create and Continue
5. Grant these roles:
   - `Vertex AI User`
   - `Storage Object Admin`
   - `Document AI API User`
6. Click Done
7. Click the service account → Keys → Add Key → JSON
8. Download the JSON file
9. Save as `backend/gcp-service-account.json`
10. In .env: `GOOGLE_APPLICATION_CREDENTIALS=./gcp-service-account.json`

---

## PART 2 — Deploy MedGemma on Vertex AI Model Garden

This is the most important step. MedGemma runs on Vertex AI as a deployed endpoint.

### Deploy MedGemma 27B (for text lab reports)

1. Go to https://console.cloud.google.com/vertex-ai/model-garden
2. Search "MedGemma" → click "MedGemma 27B Text"
3. Click "Deploy"
4. Settings:
   - Model: `medgemma-27b-text-it`
   - Region: `asia-south1` (closest to Nepal)
   - Machine type: `n1-standard-8` with `1 x NVIDIA T4 GPU`
   - Accelerator: NVIDIA Tesla T4
5. Click Deploy (takes 10-15 minutes)
6. After deployment → copy the **Endpoint ID**
   Example: `1234567890123456789`
7. Paste in .env: `MEDGEMMA_TEXT_ENDPOINT_ID=1234567890123456789`

### Deploy MedGemma 4B Multimodal (for X-Ray, MRI images)

1. Back in Model Garden → Search "MedGemma 4B"
2. Click "MedGemma 4B Multimodal" → Deploy
3. Settings:
   - Model: `medgemma-4b-it`
   - Region: `asia-south1`
   - Machine type: `n1-standard-4` with `1 x NVIDIA T4 GPU`
4. Click Deploy (takes 5-10 minutes)
5. Copy Endpoint ID → paste in .env as `MEDGEMMA_MULTIMODAL_ENDPOINT_ID`

**Cost estimate:**
  MedGemma 27B on T4: ~$0.35/hour (stop when not in use during dev)
  MedGemma 4B on T4:  ~$0.18/hour

---

## PART 3 — Google Cloud Storage Buckets

1. Go to https://console.cloud.google.com/storage
2. Create bucket → Name: `swasthya-ai-reports`
   - Region: `asia-south1`
   - Storage class: Standard
   - Access control: Uniform (no public access)
   - Encryption: Google-managed (or CMEK for HIPAA)
3. Create bucket → Name: `swasthya-ai-profiles` (same settings)

---

## PART 4 — PostgreSQL Setup

### Option A — Docker (Development)
```bash
cd infrastructure/docker
docker-compose up -d db
# PostgreSQL with pgvector at localhost:5432
```

### Option B — Google Cloud SQL (Production)
1. Cloud SQL → Create Instance → PostgreSQL 16
2. Instance ID: `swasthya-db`
3. Region: `asia-south1`
4. Machine: 1 vCPU, 3.75 GB RAM
5. Enable pgvector extension after creation:
```sql
CREATE EXTENSION IF NOT EXISTS vector;
```
6. Copy connection string → update DATABASE_URL in .env

---

## PART 5 — Firebase Setup (Push Notifications)

1. https://console.firebase.google.com → Create project
2. Project Settings → Service accounts → Generate new private key
3. Save as `backend/firebase-credentials.json`
4. Add Android/iOS app for push notification config

---

## PART 6 — Run the Backend

```bash
cd backend

# Create virtual environment
python -m venv venv
source venv/bin/activate       # Windows: venv\Scripts\activate

# Install packages
pip install -r requirements.txt

# Set up environment
cp .env.example .env
# Fill in all values from above steps

# Create DB tables + pgvector index
python scripts/create_db.py

# Start server
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Swagger UI: http://localhost:8000/api/docs
```

---

## PART 7 — Run the Frontend

```bash
cd frontend
npm install
npx expo start
# Scan QR code with Expo Go app
```

---

## PART 8 — Test MedGemma End-to-End

```bash
# 1. Register
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"full_name":"Himal Sharma","email":"himal@test.com","password":"Test1234"}'

# 2. Login
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"himal@test.com","password":"Test1234"}'
# Copy access_token

# 3. Upload CBC report (uses MedGemma 27B)
curl -X POST http://localhost:8000/api/v1/reports/upload \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -F "file=@cbc_report.pdf" \
  -F "report_type=cbc" \
  -F "report_name=CBC June 2025" \
  -F "lab_name=Patan Hospital"

# Response: {"model_used": "medgemma-27b-text", "alerts_found": 2}

# 4. Upload X-Ray (uses MedGemma 4B multimodal)
curl -X POST http://localhost:8000/api/v1/reports/upload \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -F "file=@chest_xray.jpg" \
  -F "report_type=xray" \
  -F "report_name=Chest X-Ray"

# Response: {"model_used": "medgemma-4b-multimodal"}

# 5. Ask MedGemma about the report
curl -X POST "http://localhost:8000/api/v1/reports/REPORT_ID/ask?question=Is+my+hemoglobin+normal?&language=nepali" \
  -H "Authorization: Bearer YOUR_TOKEN"

# Response: {"answer": "तपाईंको हेमोग्लोबिन...", "model": "medgemma-27b-text"}
```

---

## MODEL ROUTING SUMMARY

| Report Type | File Type | Model Used | What It Does |
|---|---|---|---|
| CBC, Lipid, Thyroid, LFT | PDF | MedGemma 27B | Reads extracted text, understands lab values |
| X-Ray | JPEG/PNG | MedGemma 4B | Reads image pixels directly, radiologist-level |
| MRI | JPEG/PNG | MedGemma 4B | Reads MRI slices, detects findings |
| CT Scan | JPEG/PNG | MedGemma 4B | Reads CT images directly |
| Any text report (Q&A) | — | MedGemma 27B + pgvector RAG | Searches patient history, answers questions |

---

## HIPAA COMPLIANCE CHECKLIST

- ✅ GCS: server-side encryption (AES-256)
- ✅ pgvector: patient data isolated by user_id filter
- ✅ JWT: tokens expire in 30 minutes
- ✅ Audit log middleware: every request logged
- ✅ GCP: HIPAA-eligible with signed BAA (contact Google Cloud sales)
- ✅ MedGemma: data stays within your GCP project, not shared
- ⚠️ Add ?ssl=require to DATABASE_URL for production RDS
- ⚠️ Enable VPC for Cloud SQL in production

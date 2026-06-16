"""
MedGemma Service via Google Vertex AI Model Garden.

═══════════════════════════════════════════════════════════════
WHAT IS MEDGEMMA AND HOW IT FITS SWASTHYA AI
═══════════════════════════════════════════════════════════════

MedGemma is Google's open medical AI model built on Gemma 3.
It has TWO variants we use:

  1. MedGemma 27B (Text Only)
     → Best for: CBC, lipid panel, liver/kidney function text reports
     → Trained on: medical literature, EHR records, lab report formats
     → 87.7% on MedQA benchmark
     → Used for: report summaries, Q&A about text lab values

  2. MedGemma 4B (Multimodal — text + image)
     → Best for: X-Ray, MRI, CT scan images
     → Trained on: chest X-rays, dermatology, histopathology, fundus
     → 81% radiologist-validated accuracy on chest X-rays
     → Used for: directly reading uploaded scan images

═══════════════════════════════════════════════════════════════
COMPLETE DATA FLOW WITH MEDGEMMA
═══════════════════════════════════════════════════════════════

UPLOAD FLOW:
  Patient uploads CBC.pdf
         ↓
  GCS upload (Google Cloud Storage)
         ↓
  Document AI OCR → extracted_text
         ↓
  parse_lab_values() → {hemoglobin: 9.2, wbc: 6500}
         ↓
  run_rules() → ALERT: hemoglobin low
         ↓
  MedGemma 27B → generate_report_summary()
  [Plain English: "Your hemoglobin is 9.2 g/dL, below normal 13-17..."]
         ↓
  embed_text_chunks() → text-embedding-004 → pgvector store
  [Each chunk embedded with user_id + report_type metadata]
         ↓
  status = "processed" + push notification sent

  Patient uploads Chest X-Ray (JPEG)
         ↓
  MedGemma 4B (multimodal) → reads the IMAGE directly
  [No OCR needed — model sees the scan pixel by pixel]
         ↓
  Returns: findings, observations, recommendations

QUERY FLOW:
  "Is my hemoglobin normal?"
         ↓
  embed question → text-embedding-004
         ↓
  pgvector cosine search:
    WHERE user_id = patient AND report_type = 'cbc'
    ORDER BY embedding <=> question_vector LIMIT 5
         ↓
  Top 5 relevant chunks → CONTEXT
         ↓
  MedGemma 27B receives:
    SYSTEM: "You are Swasthya AI. Only use context below."
    CONTEXT: [5 chunks from patient's CBC report]
    QUESTION: "Is my hemoglobin normal?"
         ↓
  MedGemma answers using ONLY real report data
  → "Your hemoglobin from your June CBC at Patan Hospital is 9.2 g/dL..."

WHY MEDGEMMA GIVES MORE ACCURATE MEDICAL ANSWERS:
  General LLMs (GPT, Claude) → trained on internet text → know medicine generally
  MedGemma → trained on ACTUAL medical records, lab reports, clinical notes
  → Understands lab report format naturally
  → Knows standard reference ranges for every test
  → Trained on FHIR health record format
  → Better at interpreting borderline values
  → Less likely to hallucinate medical values
═══════════════════════════════════════════════════════════════
"""
import vertexai
import json
import base64
import logging
from vertexai.preview.generative_models import GenerativeModel, Part, Content
from app.core.config import settings

logger = logging.getLogger(__name__)

_initialized = False

def _init_vertex():
    global _initialized
    if not _initialized:
        vertexai.init(
            project=settings.GCP_PROJECT_ID,
            location=settings.GCP_REGION,
        )
        _initialized = True


# ─────────────────────────────────────────────────────────────
# MedGemma 27B — Text Report Analysis
# ─────────────────────────────────────────────────────────────

def generate_report_summary(
    extracted_text: str,
    report_type: str,
    patient_name: str = "the patient",
    language: str = "english",
) -> str:
    """
    Generate plain-language summary of a lab report using MedGemma 27B.

    Called immediately after Document AI extracts text from upload.
    MedGemma 27B understands lab report formats natively because
    it was trained on thousands of real EHR and lab documents.

    Args:
        extracted_text: raw text from Document AI OCR
        report_type:    "cbc", "lipid", "thyroid", etc.
        patient_name:   for personalized response
        language:       "english", "nepali", "hindi"

    Returns: plain-language summary string
    """
    _init_vertex()

    lang_map = {
        "english": "Respond in simple English.",
        "nepali":  "कृपया सरल नेपाली भाषामा जवाफ दिनुहोस्।",
        "hindi":   "कृपया सरल हिंदी में उत्तर दें।",
    }

    system_prompt = f"""You are Swasthya AI, a medical report assistant for patients in Nepal.
You are powered by MedGemma, a medical AI trained on real health records.

Summarize this {report_type.upper()} medical report for {patient_name}.

RULES:
1. Start with: "Your {report_type.upper()} report shows:"
2. List each key finding on a new line
3. Mark abnormal values with WARNING: 
4. Mark normal values with NORMAL: 
5. State the exact value and the normal reference range
6. End with one of: [URGENT: See doctor immediately] [MONITOR: Follow up needed] [NORMAL: All values within range]
7. Keep it under 200 words
8. {lang_map.get(language, lang_map["english"])}
9. Do NOT make diagnoses. Only explain values."""

    prompt = f"{system_prompt}\n\nReport text:\n{extracted_text[:4000]}"

    try:
        model = GenerativeModel(
            model_name=settings.MEDGEMMA_TEXT_MODEL,
        )
        response = model.generate_content(
            prompt,
            generation_config={
                "max_output_tokens": 500,
                "temperature": 0.1,    # low = factual
                "top_p": 0.9,
            },
        )
        return response.text
    except Exception as e:
        logger.error(f"MedGemma summary failed: {e}")
        return f"Summary unavailable. Please review your {report_type} report manually."


def answer_medical_question(
    question: str,
    context_chunks: list,
    patient_name: str = "the patient",
    report_type: str = None,
    language: str = "english",
) -> str:
    """
    Answer a patient's question using MedGemma 27B with RAG context.

    This is the core Q&A function. It receives the top-K relevant
    text chunks retrieved from pgvector, then passes them to
    MedGemma 27B as context. MedGemma must ONLY use this context.

    DATA FLOW:
      pgvector returns top 5 chunks → passed here as context_chunks
      → MedGemma reads context → generates grounded answer
      → Answer uses only information from the patient's actual reports

    Args:
        question:       patient's question
        context_chunks: list of relevant text chunks from pgvector search
        patient_name:   for personalized address
        report_type:    optional, for more specific prompting
        language:       response language

    Returns: MedGemma's answer string
    """
    _init_vertex()

    lang_map = {
        "english": "Respond in simple English that a non-doctor can understand.",
        "nepali":  "कृपया सरल नेपाली भाषामा जवाफ दिनुहोस् जुन सामान्य मान्छेले बुझ्न सकोस्।",
        "hindi":   "कृपया सरल हिंदी में उत्तर दें जो एक सामान्य व्यक्ति समझ सके।",
    }

    context = "\n\n---\n\n".join(context_chunks) if context_chunks else "No report data found."

    prompt = f"""You are Swasthya AI, a personal health assistant for patients in Nepal.
You are powered by MedGemma, trained on real medical records and lab reports.

STRICT RULES:
1. ONLY use information from the PATIENT REPORT CONTEXT below
2. Do NOT add information from your training data
3. If the answer is not in the context, say: "I couldn't find this in your uploaded reports."
4. Address {patient_name} directly by name
5. State exact values with units (e.g. "9.2 g/dL")
6. State the normal reference range for each value you mention
7. If abnormal: clearly say "This is BELOW/ABOVE normal"
8. If critical: end with "Please see a doctor immediately"
9. {lang_map.get(language, lang_map["english"])}
10. Keep answer under 200 words

PATIENT REPORT CONTEXT (from {patient_name}'s uploaded reports):
{context}

Patient's Question: {question}

Answer:"""

    try:
        model = GenerativeModel(model_name=settings.MEDGEMMA_TEXT_MODEL)
        response = model.generate_content(
            prompt,
            generation_config={"max_output_tokens": 512, "temperature": 0.1, "top_p": 0.9},
        )
        return response.text
    except Exception as e:
        logger.error(f"MedGemma Q&A failed: {e}")
        return "I'm unable to answer right now. Please try again."


# ─────────────────────────────────────────────────────────────
# MedGemma 4B Multimodal — Read X-Ray / MRI Images Directly
# ─────────────────────────────────────────────────────────────

def analyze_medical_image(
    image_bytes: bytes,
    image_mime_type: str,
    report_type: str,
    patient_name: str = "the patient",
    language: str = "english",
) -> dict:
    """
    Analyze a medical image (X-Ray, MRI, CT scan) using MedGemma 4B Multimodal.

    THIS IS UNIQUE TO MEDGEMMA — General LLMs cannot do this.
    MedGemma 4B was trained specifically on:
      - Chest X-rays (81% radiologist-validated accuracy)
      - Dermatology images
      - Fundus (eye) photography
      - Histopathology slides
      - MRI slices (MedGemma 1.5: 65% accuracy on MRI findings)

    DATA FLOW:
      Patient uploads X-Ray JPEG
        → image_bytes passed here directly (no OCR needed)
        → MedGemma 4B sees the actual pixels
        → Returns: findings, observations, severity, recommendations

    Args:
        image_bytes:     raw image bytes (JPEG/PNG)
        image_mime_type: "image/jpeg" or "image/png"
        report_type:     "xray", "mri", "ct_scan", "dermatology"
        patient_name:    for personalized response
        language:        response language

    Returns:
        {
            "findings": str,       # what MedGemma sees in the image
            "observations": list,  # specific observations
            "severity": str,       # normal/mild/moderate/severe
            "recommendation": str, # what patient should do
            "raw_response": str    # full MedGemma response
        }
    """
    _init_vertex()

    lang_map = {
        "english": "Respond in simple English.",
        "nepali":  "कृपया सरल नेपाली भाषामा जवाफ दिनुहोस्।",
        "hindi":   "कृपया सरल हिंदी में उत्तर दें।",
    }

    system_text = f"""You are Swasthya AI analyzing a {report_type} for {patient_name} in Nepal.
You are MedGemma, trained specifically on medical images.

Analyze this medical image and provide:
1. FINDINGS: What you observe in this image
2. ABNORMALITIES: List any concerning findings (or say "None detected")
3. SEVERITY: [NORMAL / MILD / MODERATE / SEVERE]
4. RECOMMENDATION: What the patient should do next

IMPORTANT:
- Be specific about what you see
- Mention anatomical structures when relevant
- If you see something that needs urgent attention, say so clearly
- {lang_map.get(language, lang_map["english"])}
- Do NOT make a final diagnosis — only describe observations
- Always end with: "Please show this report to your doctor for final interpretation." """

    try:
        model = GenerativeModel(model_name=settings.MEDGEMMA_MULTIMODAL_MODEL)

        # MedGemma 4B receives both text instructions and the image
        image_part = Part.from_data(data=image_bytes, mime_type=image_mime_type)
        text_part = Part.from_text(system_text)

        response = model.generate_content(
            [text_part, image_part],
            generation_config={"max_output_tokens": 600, "temperature": 0.1},
        )

        raw = response.text

        # Parse severity from response
        severity = "unknown"
        for level in ["SEVERE", "MODERATE", "MILD", "NORMAL"]:
            if level in raw.upper():
                severity = level.lower()
                break

        return {
            "findings": raw,
            "severity": severity,
            "recommendation": "Please show this to your doctor for final interpretation.",
            "raw_response": raw,
            "model_used": "medgemma-4b-multimodal",
        }

    except Exception as e:
        logger.error(f"MedGemma image analysis failed: {e}")
        return {
            "findings": "Image analysis unavailable. Please consult your doctor.",
            "severity": "unknown",
            "recommendation": "Please show this image to your doctor.",
            "raw_response": "",
            "model_used": "medgemma-4b-multimodal",
        }

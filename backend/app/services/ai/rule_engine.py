"""
Rule-Based Alert Engine — runs BEFORE MedGemma.
Fast threshold checks that catch obvious abnormals instantly.
MedGemma then provides the detailed explanation.
"""
import re, logging
from typing import Optional

logger = logging.getLogger(__name__)

THRESHOLDS = {
    "hemoglobin": {
        "male":   {"critical_low":7.0,"low":13.0,"high":17.5,"critical_high":20.0,"unit":"g/dL"},
        "female": {"critical_low":7.0,"low":12.0,"high":15.5,"critical_high":20.0,"unit":"g/dL"},
    },
    "wbc":         {"default":{"critical_low":2.0,"low":4.0,"high":11.0,"critical_high":30.0,"unit":"×10³/µL"}},
    "platelets":   {"default":{"critical_low":50.0,"low":150.0,"high":400.0,"critical_high":1000.0,"unit":"×10³/µL"}},
    "glucose_fasting":{"default":{"critical_low":50.0,"low":70.0,"high":100.0,"critical_high":400.0,"unit":"mg/dL"}},
    "hba1c":       {"default":{"low":4.0,"high":5.7,"critical_high":14.0,"unit":"%"}},
    "creatinine":  {
        "male":   {"low":0.7,"high":1.3,"critical_high":10.0,"unit":"mg/dL"},
        "female": {"low":0.5,"high":1.1,"critical_high":10.0,"unit":"mg/dL"},
    },
    "sodium":      {"default":{"critical_low":120.0,"low":135.0,"high":145.0,"critical_high":160.0,"unit":"mEq/L"}},
    "potassium":   {"default":{"critical_low":2.5,"low":3.5,"high":5.0,"critical_high":6.5,"unit":"mEq/L"}},
    "sgpt":        {"default":{"low":7.0,"high":56.0,"critical_high":1000.0,"unit":"U/L"}},
    "sgot":        {"default":{"low":10.0,"high":40.0,"critical_high":1000.0,"unit":"U/L"}},
    "tsh":         {"default":{"critical_low":0.01,"low":0.4,"high":4.0,"critical_high":20.0,"unit":"mIU/L"}},
    "total_cholesterol":{"default":{"low":100.0,"high":200.0,"critical_high":300.0,"unit":"mg/dL"}},
    "triglycerides":    {"default":{"low":50.0,"high":150.0,"critical_high":500.0,"unit":"mg/dL"}},
}

ALIASES = {
    "hb":"hemoglobin","haemoglobin":"hemoglobin",
    "wbc count":"wbc","total wbc":"wbc",
    "platelet count":"platelets","plt":"platelets",
    "fbs":"glucose_fasting","fasting blood sugar":"glucose_fasting",
    "glycated hemoglobin":"hba1c",
    "serum creatinine":"creatinine",
    "serum sodium":"sodium","serum potassium":"potassium",
    "alt":"sgpt","ast":"sgot",
    "thyroid stimulating hormone":"tsh",
    "cholesterol":"total_cholesterol",
}

def normalize(name: str) -> str:
    clean = name.lower().strip()
    return ALIASES.get(clean, clean.replace(" ","_"))

def check_value(parameter: str, value: float, gender: str = "male") -> Optional[dict]:
    key = normalize(parameter)
    rule = THRESHOLDS.get(key)
    if not rule: return None
    t = rule.get("male" if gender=="male" else "female", rule.get("default",{}))
    unit = t.get("unit","")
    severity = message = None
    if t.get("critical_low") and value <= t["critical_low"]:
        severity,message = "critical",f"{parameter.title()} is critically low ({value} {unit}). Seek immediate attention."
    elif t.get("critical_high") and value >= t["critical_high"]:
        severity,message = "critical",f"{parameter.title()} is critically high ({value} {unit}). Seek immediate attention."
    elif t.get("low") and value < t["low"]:
        severity,message = "moderate",f"{parameter.title()} is below normal ({value} {unit}). Consult your doctor."
    elif t.get("high") and value > t["high"]:
        severity,message = "moderate",f"{parameter.title()} is above normal ({value} {unit}). Consult your doctor."
    if severity:
        return {"parameter":key,"display_name":parameter.title(),"value":value,"unit":unit,
                "severity":severity,"message":message,
                "normal_range":f"{t.get('low','?')}–{t.get('high','?')} {unit}","alert":True}
    return None

def run_rules(parsed_values: dict, gender: str = "male") -> list:
    alerts = []
    for k,v in parsed_values.items():
        try:
            r = check_value(k, float(v), gender)
            if r: alerts.append(r)
        except: pass
    alerts.sort(key=lambda x: {"critical":0,"high":1,"moderate":2,"low":3}.get(x["severity"],9))
    return alerts

def parse_lab_values(text: str) -> dict:
    values = {}
    pattern = re.compile(r"([A-Za-z][A-Za-z0-9\s\(\)\.]{1,40}?)\s*[:\|]?\s*([0-9]+(?:[,\.][0-9]+)?)", re.IGNORECASE)
    for line in text.split("\n"):
        m = pattern.search(line)
        if m:
            try: values[m.group(1).strip().lower()] = float(m.group(2).replace(",",""))
            except: pass
    return values

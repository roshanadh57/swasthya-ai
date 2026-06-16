import logging
from app.core.config import settings

logger = logging.getLogger(__name__)
_initialized = False

def _init():
    global _initialized
    if _initialized: return
    try:
        import firebase_admin
        from firebase_admin import credentials
        cred = credentials.Certificate(settings.FIREBASE_CREDENTIALS_PATH)
        firebase_admin.initialize_app(cred)
        _initialized = True
    except Exception as e:
        logger.warning(f"Firebase not configured: {e}")

def send_push(fcm_token: str, title: str, body: str, data: dict = None, high_priority: bool = False) -> bool:
    _init()
    try:
        from firebase_admin import messaging
        msg = messaging.Message(
            notification=messaging.Notification(title=title, body=body),
            data={k: str(v) for k,v in (data or {}).items()},
            token=fcm_token,
            android=messaging.AndroidConfig(priority="high" if high_priority else "normal"),
        )
        messaging.send(msg)
        return True
    except Exception as e:
        logger.error(f"Push failed: {e}")
        return False

def send_health_alert(fcm_token: str, parameter: str, severity: str, message: str, report_id: str) -> bool:
    titles = {"critical":"🚨 Critical Alert","high":"⚠️ Health Alert","moderate":"📋 Advisory","low":"ℹ️ Note"}
    return send_push(fcm_token, titles.get(severity,"Health Update"), message,
                     {"report_id":report_id,"parameter":parameter,"severity":severity},
                     high_priority=(severity=="critical"))

def send_report_ready(fcm_token: str, report_name: str) -> bool:
    return send_push(fcm_token, "Report Ready ✅", f"Your {report_name} has been analyzed by MedGemma AI.")

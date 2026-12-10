"""
Lazy singleton برای Firebase Admin SDK.

اولویت‌بندی credential:
  1. FIREBASE_SERVICE_ACCOUNT_FILE  → مسیر فایل JSON
  2. FIREBASE_SERVICE_ACCOUNT_JSON  → محتوای JSON (برای Docker/CI با env var)
  3. Application Default Credentials (برای Google Cloud / Cloud Run)

اگر هیچ‌کدام نباشد، push غیرفعال می‌شود و فقط warning لاگ می‌شود.
"""

import json
import logging
import threading

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_app = None          # firebase_admin.App یا sentinel False
_messaging = None    # firebase_admin.messaging module


def _init_firebase():
    """یک بار Firebase Admin را init می‌کند. Thread-safe."""
    global _app, _messaging
    with _lock:
        if _app is not None:
            return _app is not False

        try:
            import firebase_admin
            from firebase_admin import credentials, messaging as fb_messaging
            from django.conf import settings

            cred = None

            # روش ۱: فایل JSON
            file_path = getattr(settings, "FIREBASE_SERVICE_ACCOUNT_FILE", "")
            if file_path:
                cred = credentials.Certificate(file_path)
                logger.info("Firebase: using service account file → %s", file_path)

            # روش ۲: JSON string در env
            if cred is None:
                json_str = getattr(settings, "FIREBASE_SERVICE_ACCOUNT_JSON", "")
                if json_str:
                    service_account_info = json.loads(json_str)
                    cred = credentials.Certificate(service_account_info)
                    logger.info("Firebase: using service account JSON from env var")

            # روش ۳: Application Default Credentials
            if cred is None:
                cred = credentials.ApplicationDefault()
                logger.info("Firebase: using Application Default Credentials")

            if not firebase_admin._apps:
                _app = firebase_admin.initialize_app(cred)
            else:
                _app = firebase_admin.get_app()

            _messaging = fb_messaging
            logger.info("Firebase Admin SDK initialized ✓")
            return True

        except Exception as exc:
            _app = False   # sentinel: نمی‌خواهیم دوباره تلاش کنیم
            logger.warning(
                "Firebase Admin SDK could not be initialized — push notifications disabled. "
                "Error: %s",
                exc,
            )
            return False


def get_messaging():
    """
    firebase_admin.messaging module را برمی‌گرداند یا None اگر SDK init نشده باشد.
    Usage:
        messaging = get_messaging()
        if messaging:
            messaging.send(...)
    """
    if _app is None:
        _init_firebase()
    return _messaging if _app and _app is not False else None

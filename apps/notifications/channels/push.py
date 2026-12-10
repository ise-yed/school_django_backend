import logging

from apps.notifications.channels.base import BaseNotificationChannel
from apps.notifications.firebase_client import get_messaging
from apps.notifications.models import FCMDevice

logger = logging.getLogger(__name__)


class PushChannel(BaseNotificationChannel):
    """کانال ارسال پوش‌نوتیفیکیشن موبایل از طریق Firebase Cloud Messaging (FCM)."""

    def send(self, recipient: str, subject: str, body: str, **kwargs) -> str | None:
        """
        recipient: user_id (str)
        subject:   عنوان نوتیفیکیشن
        body:      متن نوتیفیکیشن
        kwargs:
            school_id (int|None): فیلتر روی مدرسه
            data (dict|None):     payload اضافی برای اپ
        """
        school_id = kwargs.get("school_id")
        extra_data: dict = kwargs.get("data") or {}

        # ۱. دریافت توکن‌های فعال کاربر
        devices = FCMDevice.objects.filter(user_id=recipient, is_active=True)
        if school_id:
            devices = devices.filter(school_id=school_id)

        tokens = list(devices.values_list("registration_id", flat=True))
        if not tokens:
            logger.debug("PushChannel: no active FCM device for user_id=%s", recipient)
            return "no_active_device"

        messaging = get_messaging()

        # ۲. اگر SDK راه‌اندازی نشده → فقط لاگ می‌کنیم (حالت توسعه/تست)
        if messaging is None:
            logger.info(
                "PUSH (stub) → user_id=%s tokens=%s | %s: %s",
                recipient,
                [t[:16] for t in tokens],
                subject,
                body,
            )
            return f"stub:{len(tokens)}"

        # ۳. ساخت payload data (مقادیر باید str باشند)
        str_data = {str(k): str(v) for k, v in extra_data.items() if v is not None}
        str_data.setdefault("title", subject)
        str_data.setdefault("body", body)

        notification = messaging.Notification(title=subject, body=body)

        # ۴. ارسال batch (حداکثر ۵۰۰ توکن در هر درخواست)
        sent_count = 0
        invalid_tokens = []

        for chunk in _chunks(tokens, 500):
            messages = [
                messaging.Message(
                    notification=notification,
                    data=str_data,
                    android=messaging.AndroidConfig(priority="high"),
                    apns=messaging.APNSConfig(
                        payload=messaging.APNSPayload(
                            aps=messaging.Aps(sound="default", badge=1)
                        )
                    ),
                    token=token,
                )
                for token in chunk
            ]
            try:
                batch_response = messaging.send_each(messages)
                for idx, resp in enumerate(batch_response.responses):
                    if resp.success:
                        sent_count += 1
                    else:
                        err = resp.exception
                        token = chunk[idx]
                        logger.warning(
                            "FCM send failed for token %s…: %s", token[:16], err
                        )
                        # توکن منقضی یا نامعتبر → غیرفعال کن
                        if _is_invalid_token_error(err):
                            invalid_tokens.append(token)
            except Exception as exc:
                logger.exception("FCM batch send error: %s", exc)

        # ۵. غیرفعال کردن توکن‌های منقضی/نامعتبر
        if invalid_tokens:
            deactivated = FCMDevice.objects.filter(
                registration_id__in=invalid_tokens
            ).update(is_active=False)
            logger.info(
                "Deactivated %d invalid FCM token(s) for user_id=%s",
                deactivated,
                recipient,
            )

        logger.info(
            "FCM sent %d/%d messages for user_id=%s | subject=%s",
            sent_count,
            len(tokens),
            recipient,
            subject,
        )
        return f"fcm:{sent_count}" if sent_count else "fcm:0"


# ─── helpers ────────────────────────────────────────────────────────────────

def _chunks(lst: list, size: int):
    for i in range(0, len(lst), size):
        yield lst[i : i + size]


def _is_invalid_token_error(error) -> bool:
    """آیا خطا نشان‌دهنده توکن منقضی یا نامعتبر است؟"""
    if error is None:
        return False
    code = getattr(error, "code", "") or ""
    invalid_codes = {
        "registration-token-not-registered",
        "invalid-registration-token",
        "invalid-argument",
    }
    return code in invalid_codes

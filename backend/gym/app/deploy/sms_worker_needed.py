#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""آیا کارگرِ پیامک همین حالا کاری دارد؟ (ExecCondition ِ cheghar-sms-worker.service)

دیتابیس را فقط‌خواندنی و بی‌جنگو نگاه می‌کند تا هر دقیقه یک جنگوی کامل بالا نیاید (سرور کم‌حافظه است).
ورودی: مسیرِ db.sqlite3. خروجی: کدِ ۰ = کار هست، ۱ = نیست (systemd سرویس را رد می‌کند). خطای خواندن ⇒ ۰ تا خودِ کارگر تصمیم بگیرد.
"""
import sqlite3
import sys
from datetime import datetime, timedelta, timezone


def needed(path):
    """شرط‌ها همان کارهای app/sms_bulk.run است: صفِ سررسیده، دستهٔ نیمه‌کاره، لغوِ زمان‌بندی، پرسیدنِ تحویلِ انبوه و کدِ ورود، ردیفِ بی‌حالت، اعتبارِ کهنه."""
    def ts(delta=timedelta()):
        """زمانِ UTC به شکلِ ذخیرهٔ جنگو در SQLite."""
        return (datetime.now(timezone.utc) + delta).strftime('%Y-%m-%d %H:%M:%S.%f')
    con = sqlite3.connect('file:%s?mode=ro' % path, uri=True, timeout=5)
    try:
        return any(con.execute(q, a).fetchone() for q, a in (
            ("SELECT 1 FROM app_smscampaign WHERE status IN ('queued','sending') AND (next_try_at IS NULL OR next_try_at<=?) "
             "AND (scheduled_at IS NULL OR scheduled_at<=?) LIMIT 1", (ts(), ts(timedelta(hours=2)))),
            ("SELECT 1 FROM app_smsbatch WHERE status='sending' OR (status='accepted' AND next_poll_at<=?) LIMIT 1", (ts(),)),
            ("SELECT 1 FROM app_smsbatch b JOIN app_smscampaign c ON c.id=b.campaign_id WHERE c.status='cancelled' AND b.status='accepted' "
             "AND b.error='' AND b.pack_id<>'' AND b.send_at>? LIMIT 1", (ts(),)),
            ("SELECT 1 FROM app_smssettings WHERE smsir_key_enc<>'' AND (otp_method='smsir' OR bulk_method='smsir') "
             "AND (credit_at IS NULL OR credit_at<? OR (credit_at<? AND EXISTS (SELECT 1 FROM app_smsproviderlog l WHERE l.ok=1 "
             "AND l.created_at>app_smssettings.credit_at))) LIMIT 1", (ts(timedelta(hours=-6)), ts(timedelta(minutes=-30)))),
            # chgsmsdash: وضعیتِ تحویلِ کدهای ورود
            ("SELECT 1 FROM app_smsproviderlog WHERE next_poll_at<=? LIMIT 1", (ts(),)),
            ("SELECT 1 FROM app_smsproviderlog WHERE state='' LIMIT 1", ()),
        ))
    finally:
        con.close()


if __name__ == '__main__':
    try:
        sys.exit(0 if needed(sys.argv[1]) else 1)
    except sqlite3.Error as exc:
        print('sms_worker_needed: %s' % type(exc).__name__)
        sys.exit(0)

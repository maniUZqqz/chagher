# -*- coding: utf-8 -*-
"""سرورِ ساختگیِ sms.ir برای آزمون‌ها (HTTP ِ واقعی روی 127.0.0.1)؛ هیچ درخواستی به api.sms.ir نمی‌رود و کلید ساختگی است."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FAKE_KEY = 'fake-test-key-0123456789abcdXYZW'


class FakeSmsIr:
    """درخواست‌ها را در calls نگه می‌دارد و پاسخِ بعدی را از queue (یا پاسخِ موفقِ پیش‌فرض) می‌دهد.

    عضوِ queue: (کدِ HTTP، بدنه) یا 'timeout' (دیر جواب می‌دهد) یا 'drop' (اتصال را وسطِ کار می‌بندد)؛ فقط برای درخواست‌های ارسال/لغو مصرف می‌شود."""

    def __init__(self):
        """سرور را روی درگاهِ آزاد بالا می‌آورد."""
        self.calls, self.queue, self.credit, self.lines, self.packs, self.n = [], [], 165.3, [30001234567890, 10001234], {}, 0
        self.templates = {}          # شناسه ⇒ (status، نام‌های پارامتر، دلیل)؛ نبود ⇒ تأییدشده با CODE؛ None ⇒ پیدا نشد؛ 'timeout' ⇒ دیر
        fake = self

        class Handler(BaseHTTPRequestHandler):
            """پاسخ‌دهندهٔ GET/POST/DELETE."""

            def log_message(self, *args):
                """بی‌لاگ."""

            def _go(self):
                """درخواست را ثبت و پاسخ را می‌فرستد."""
                body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
                path = self.path.split('/v1/', 1)[-1]
                data = json.loads(body) if body else None
                fake.calls.append((self.command, path, data, self.headers.get('X-API-KEY')))
                answer = fake.queue.pop(0) if fake.queue and (path.startswith('send/') and self.command != 'GET') else fake.default(self.command, path, data)
                if answer == 'timeout':
                    time.sleep(1.2)
                    answer = (200, {'status': 1, 'data': {}})
                if answer == 'drop':
                    self.close_connection = True
                    self.connection.close()
                    return
                raw = answer[1].encode() if isinstance(answer[1], str) else json.dumps(answer[1]).encode()
                try:
                    self.send_response(answer[0])
                    self.send_header('Content-Length', str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                except OSError:
                    pass
            do_GET = do_POST = do_DELETE = _go

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = 'http://127.0.0.1:%d/v1/' % self.server.server_port
        threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True).start()

    def default(self, method, path, data):
        """پاسخِ موفق به شکلِ مستندِ sms.ir."""
        ok = lambda d: (200, {'status': 1, 'message': 'ok', 'data': d})          # noqa: E731
        if path == 'credit':
            return ok(self.credit)
        if path == 'line':
            return ok(self.lines)
        if path.startswith('templates/'):
            tid = int(path.rsplit('/', 1)[-1])
            t = self.templates.get(tid, (2, ['CODE'], None))
            if t == 'timeout':
                return t
            if t is None:
                return 400, {'status': 120, 'message': 'x', 'data': None}
            return ok({'id': tid, 'title': 'Chagher', 'templateText': 'x', 'type': 1, 'parameters': [{'name': n, 'description': None} for n in t[1]],
                       'status': t[0], 'rejectionReason': t[2], 'creationDateTime': 0})
        if path.startswith('send/pack/'):
            return ok(self.packs.get(path.rsplit('/', 1)[-1], []))
        if path.startswith('send/scheduled/'):
            return ok({'returnedCreditCount': 1, 'smsCount': 1})
        if path == 'send/verify':
            return ok({'messageId': 89545112, 'cost': 1.0})
        self.n += 1
        ids = [self.n * 1000 + i for i, _ in enumerate(data['mobiles'])]
        return ok({'packId': 'pack-%d' % self.n, 'messageIds': ids, 'cost': 2.0 * len(ids)})

    def sent(self):
        """فقط درخواست‌های ارسالِ انبوه."""
        return [c for c in self.calls if c[1] in ('send/bulk', 'send/likeToLike')]

    def stop(self):
        """سرور را می‌بندد."""
        self.server.shutdown()
        self.server.server_close()

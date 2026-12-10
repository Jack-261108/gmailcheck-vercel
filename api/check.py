# -*- coding: utf-8 -*-
"""
POST /api/check —— 无状态批处理检测（Vercel Serverless）

与本地版 (replica/app.py) 的区别：
  本地版是常驻进程 + 内存任务队列 + 轮询；
  Serverless 每次请求独立、无状态、有超时，所以改成「同步批处理」：
  一次请求最多 8 条，内部线程池并发探测，前端负责切片与聚合。

请求体:
  {"mails": ["a@b.com", ...], "mailtype": 0|1}
响应:
  {"status":"success","results":[{"email":..,"status":"good|unexist|remaining","reason":..}],
   "invalid":[{"line":..,"value":..,"reason":..}],"elapsed":1.2}
"""
from http.server import BaseHTTPRequestHandler
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _lib import GMAIL_DOMAINS, MAX_PER_REQUEST, normalize, run_batch  # noqa: E402


class handler(BaseHTTPRequestHandler):
    def _json(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._json(400, {"status": "error", "message": "invalid json"})

        raw = data.get("mails") or []
        if isinstance(raw, str):
            raw = [x for x in raw.splitlines() if x.strip()]
        if not isinstance(raw, list) or not raw:
            return self._json(400, {"status": "error", "message": "请填写邮箱后再提交"})
        if len(raw) > MAX_PER_REQUEST:
            return self._json(400, {
                "status": "error",
                "message": f"serverless 单次最多 {MAX_PER_REQUEST} 条，请前端切片提交",
                "max_per_request": MAX_PER_REQUEST})

        try:
            mailtype = int(data.get("mailtype", 0))
        except Exception:
            mailtype = 0
        if mailtype not in (0, 1):
            mailtype = 0

        mails, invalid, seen = [], [], set()
        for i, item in enumerate(raw, 1):
            addr, err = normalize(item, mailtype)
            if err:
                invalid.append({"line": i, "value": str(item)[:80], "reason": err})
                continue
            # Serverless 封了 25 端口，跑不了 SMTP，AccountChooser 又只认 Google 域名。
            # 非 Google 域名在这里就拦掉，不要让它落进 remaining 让人以为能重试。
            if addr.split("@")[-1].lower() not in GMAIL_DOMAINS:
                invalid.append({"line": i, "value": str(item)[:80],
                                "reason": "non_google_domain"})
                continue
            if addr in seen:
                continue
            seen.add(addr)
            mails.append(addr)

        if not mails:
            return self._json(400, {"status": "error", "message": "没有可用数据", "invalid": invalid})

        results, elapsed = run_batch(mails)
        return self._json(200, {
            "status": "success",
            "results": results,
            "invalid": invalid,
            "elapsed": elapsed,
            "max_per_request": MAX_PER_REQUEST,
        })

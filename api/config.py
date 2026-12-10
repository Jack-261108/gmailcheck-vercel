# -*- coding: utf-8 -*-
"""GET /api/config —— 前端启动时读取运行参数"""
from http.server import BaseHTTPRequestHandler
import json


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

    def do_GET(self):
        self._json(200, {
            "mode": "serverless",
            "max_per_request": 8,
            "concurrency": 8,
            "probe_timeout": 7.0,
            "features": {
                "disabled": False,   # recovery 通道失效，disabled/verify 暂不支持
                "verify": False,
                "cache": False,      # 无状态，无缓存
            },
        })

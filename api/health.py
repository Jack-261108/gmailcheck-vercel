# -*- coding: utf-8 -*-
"""
GET /api/health —— 出口 IP 与通道自检

Serverless 的出口 IP 是共享的数据中心 IP，极可能被 Google 风控。
风控的表现是：所有账号都被判 unexist（假阴性），而且不会报错。
所以必须有一个探针：用一个已知存在的对照账号 + 一个必然不存在的随机串，
两个都判对才算当前出口可用。
"""
from http.server import BaseHTTPRequestHandler
import json
import os
import random
import string
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _lib import probe  # noqa: E402  复用同目录的判定逻辑

# 多个对照账号：任一判 good 即认为出口可用，避免单个账号被注销导致误报
CONTROLS = ["support@gmail.com", "nnuser2@gmail.com"]
BUDGET = 8.0


def random_addr():
    return "".join(random.choice(string.ascii_lowercase) for _ in range(24)) + "@gmail.com"


def egress_ip():
    try:
        req = urllib.request.Request("https://api.ipify.org?format=json",
                                     headers={"User-Agent": "curl/8"})
        with urllib.request.urlopen(req, timeout=4) as r:
            return json.loads(r.read()).get("ip")
    except Exception:
        return None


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
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.end_headers()

    def do_GET(self):
        t0 = time.time()
        ctrl_results = []
        for c in CONTROLS:
            st, reason = probe(c)
            ctrl_results.append({"email": c, "status": st, "reason": reason, "expect": "good"})
        ctrl_st = "good" if any(r["status"] == "good" for r in ctrl_results) else \
                  (ctrl_results[0]["status"] if ctrl_results else "remaining")
        ctrl_reason = ctrl_results[0]["reason"] if ctrl_results else ""

        rnd = random_addr()
        rnd_st, rnd_reason = probe(rnd)

        ok = (ctrl_st == "good" and rnd_st == "unexist")
        verdict = "ok" if ok else "blocked"
        if ctrl_st == "remaining" or rnd_st == "remaining":
            verdict = "unreachable"

        hint = {
            "ok": "出口可用，判定可信",
            "blocked": "出口 IP 被 Google 风控：对照账号被判 unexist，此时所有结果都是假阴性",
            "unreachable": "出口无法访问 accounts.google.com 或超时",
        }[verdict]

        self._json(200, {
            "verdict": verdict,
            "hint": hint,
            "egress_ip": egress_ip(),
            "control": ctrl_results[0] if ctrl_results else {},
            "controls": ctrl_results,
            "random": {"email": rnd, "status": rnd_st, "reason": rnd_reason, "expect": "unexist"},
            "elapsed": round(time.time() - t0, 2),
        })

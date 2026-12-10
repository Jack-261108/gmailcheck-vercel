# -*- coding: utf-8 -*-
"""
_lib.py —— 检测核心（Vercel 不会把下划线开头的文件暴露成路由，可安全放共享代码）
"""
import concurrent.futures
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request

MAX_PER_REQUEST = 8          # 单次请求最多检测条数（受函数超时约束）
WORKERS = 8                  # 线程池并发
PROBE_TIMEOUT = 7.0          # 单条探测超时（秒）
BUDGET = 9.0                 # 整批预算，超出即把未完成的标记为 remaining

UAS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
]
CHOOSER = "https://accounts.google.com/AccountChooser?Email={email}&continue=https://myaccount.google.com/"
MAIL_RE = re.compile(r"^([a-zA-Z0-9_.\-])+@(([a-zA-Z0-9\-])+\.)+([a-zA-Z0-9]{2,8})+$")

# 可选出口代理：本地调试时设 HTTPS_PROXY 即可；Vercel 上不设，走默认直连
_PROXY = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
if _PROXY:
    _OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({"http": _PROXY, "https": _PROXY}))
else:
    _OPENER = urllib.request.build_opener()


GMAIL_DOMAINS = ("gmail.com", "googlemail.com")


def normalize(raw, mailtype):
    """返回 (规范化地址, 错误原因)

    mailtype=0 个人模式：只接受 @gmail.com / @googlemail.com，绝不静默改写其它域名。
    mailtype=1 兼容模式：任意合法邮箱，域名统一小写。
    """
    s = str(raw).strip()
    if not s:
        return None, "empty"

    if mailtype == 0:
        if "@" not in s:
            s = s.lower() + "@gmail.com"
        else:
            local, _, dom = s.rpartition("@")
            if dom.lower() not in GMAIL_DOMAINS:
                return None, "not_gmail_domain"
            if "@" in local:
                return None, "invalid_local_part"
            s = local.lower() + "@gmail.com"
        local = s.split("@")[0]
        if not local or not re.fullmatch(r"[a-zA-Z0-9._\-]{1,30}", local):
            return None, "invalid_local_part"
        return s, None

    local, _, dom = s.rpartition("@")
    if "@" in local or not local or not dom:
        return None, "invalid_format"
    s = local + "@" + dom.lower()
    if not MAIL_RE.match(s):
        return None, "invalid_format"
    return s, None


def probe(email):
    """AccountChooser 重定向判定。返回 good / unexist / remaining

    只对 Google 域名有效。Vercel 封 25 端口跑不了 SMTP，
    对非 Google 域名只能返回 remaining，不能拿 AccountChooser 硬判。
    """
    domain = email.split("@")[-1].lower()
    if domain not in GMAIL_DOMAINS:
        return "remaining", "non-google-domain"

    url = CHOOSER.format(email=urllib.parse.quote(email, safe="@"))
    req = urllib.request.Request(url, headers={
        "User-Agent": random.choice(UAS),
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    })
    try:
        with _OPENER.open(req, timeout=PROBE_TIMEOUT) as r:
            final = r.geturl() or url
            code = r.status
    except urllib.error.HTTPError as e:
        final, code = (e.geturl() or url), e.code
    except Exception:
        return "remaining", "network"

    if code >= 500 or code == 429:
        return "remaining", f"http-{code}"
    if "accountchooser" in final or "rip=1" in final:
        return "unexist", "chooser"
    if "/signin/identifier" in final or "/signin/challenge" in final:
        return "good", "chooser"
    return "remaining", "unexpected-redirect"


def run_batch(mails):
    t0 = time.time()
    out = []
    ex = concurrent.futures.ThreadPoolExecutor(max_workers=min(WORKERS, len(mails) or 1))
    try:
        futs = {ex.submit(probe, m): m for m in mails}
        try:
            for fut in concurrent.futures.as_completed(futs, timeout=BUDGET):
                m = futs[fut]
                try:
                    st, reason = fut.result()
                except Exception:
                    st, reason = "remaining", "exception"
                out.append({"email": m, "status": st, "reason": reason})
        except concurrent.futures.TimeoutError:
            pass          # 超出预算的条目在下面统一标记为 remaining
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    done = {r["email"] for r in out}
    for m in mails:
        if m not in done:
            out.append({"email": m, "status": "remaining", "reason": "timeout"})
    return out, round(time.time() - t0, 2)

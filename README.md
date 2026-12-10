# Vercel 部署包

koko.gmailcheck 复刻版的 Serverless 版本：前端静态托管 + 3 个 Python Function。

## 一键部署

```bash
cd koko-gmailcheck/vercel
npx vercel            # 首次：登录 → 关联项目 → 部署
npx vercel --prod     # 生产环境
```

本地预览（需要 Vercel CLI）：

```bash
npx vercel dev        # http://localhost:3000
```

纯本地调试不装 CLI 也行，用一个 shim 把 `api/*.py` 挂到标准库 http.server 上即可（见仓库外 `/tmp/vshim.py` 思路）。

## 目录

```
vercel/
├── api/
│   ├── check.py      POST /api/check    同步批处理，单次最多 8 条
│   ├── health.py     GET  /api/health   出口 IP + 通道自检
│   └── config.py     GET  /api/config   前端启动参数
├── public/
│   ├── index.html
│   ├── style.css
│   └── app.js        切片提交 + 前端聚合
└── vercel.json       函数超时 30s、缓存头
```

零依赖，不需要 `requirements.txt`——只用标准库（`http.server` / `urllib` / `smtplib`）。

## 为 Serverless 做的改造

本地版是常驻进程 + 内存任务队列 + 轮询，这套在 Serverless 上不成立（每次请求独立实例、无状态、有超时）。改造点：

| 本地版 | Vercel 版 |
|---|---|
| `POST /api/check` 建任务 → `GET /api/task/{id}` 轮询 | 单请求同步检测 8 条，直接返回结果 |
| 服务端保存任务状态 | 前端切片、并发 3 路、自己聚合 |
| `cache.json` 24h 缓存 | 无缓存（实例不共享） |
| 不限条数 | 单次 ≤ 8 条，超出返回 400 |
| 导出走服务端任务 | 前端 Blob 生成 |
| SMTP 主通道 | **无 SMTP**（见下） |

## 三个必须知道的限制

### 1. Vercel 封禁出站 25 端口 —— 没有 SMTP 通道

本地版最准的通道是 SMTP（`gmail-smtp-in.l.google.com:25` 的 `RCPT TO`），能直接判出 `good / unexist / disabled / verify`。Vercel（AWS Lambda 底座）默认封 25 端口，这条路在 Serverless 上走不通。

**结果：Vercel 版只有 `good / unexist / remaining` 三种结果，`disabled` 和 `verify` 恒为 0。**

### 2. 出口 IP 是共享的数据中心 IP，随时可能被 Google 风控

风控的表现是**静默失败**：所有账号都被判 `unexist`，不报错。所以 `api/health.py` 每次打开页面都会做一次对照自检：

```json
{"verdict":"ok","egress_ip":"...","control":{"status":"good","expect":"good"},
 "random":{"status":"unexist","expect":"unexist"}}
```

- `verdict=ok` → 出口可用，结果可信
- `verdict=blocked` → 对照账号被判错，此时**所有 unexist 都是假阴性**，页面顶部会亮红色横幅
- `verdict=unreachable` → 出口连不上 Google

这是部署后第一件要检查的事。

### 3. 函数超时

`vercel.json` 里设了 `maxDuration: 30`。单条探测超时 7s，整批预算 9s，8 条并发跑完通常 2–4s。Hobby 计划若限制更严，把 `check.py` 的 `MAX_PER_REQUEST` 调小即可，前端会自适应。

## 部署后自检

```bash
curl https://<your-app>.vercel.app/api/health
# verdict 必须是 ok，否则前端结果全部不可信

curl -X POST https://<your-app>.vercel.app/api/check \
  -H 'Content-Type: application/json' \
  -d '{"mails":["support@gmail.com"],"mailtype":1}'
# 应返回 {"status":"success","results":[{"status":"good",...}]}
```

## 建议的架构

Vercel 适合当**前端 + 演示**，不适合当**生产检测后端**：

```
Vercel (前端 + /api/check 兜底)
        │  检测请求
        ▼
自建 VPS (replica/app.py, 开 SMTP 通道 + 住宅代理)
```

VPS 版走 SMTP，能判 `disabled/verify`，准确率也更高；Vercel 版只保留 AccountChooser 兜底。前端只需把 `/api/check` 指向 VPS 域名（`app.js` 里改 `API_BASE` 即可）。

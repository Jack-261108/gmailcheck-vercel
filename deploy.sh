#!/usr/bin/env bash
# 一键部署到 Vercel
#
#   ./deploy.sh                          自动探测本地代理后部署
#   ./deploy.sh --proxy http://127.0.0.1:7897
#   VERCEL_TOKEN=xxx ./deploy.sh         CI / 无浏览器环境
set -euo pipefail
cd "$(dirname "$0")"

CLI="npx --yes vercel@latest"
PROXY="${HTTPS_PROXY:-}"

# 解析 --proxy
while [[ $# -gt 0 ]]; do
  case "$1" in
    --proxy) PROXY="$2"; shift 2 ;;
    *) shift ;;
  esac
done

# 没指定就探测常见本地代理端口
if [[ -z "$PROXY" ]]; then
  for p in 7890 7897 1087 6152 8889 1080; do
    if nc -z -G 1 127.0.0.1 "$p" 2>/dev/null; then
      PROXY="http://127.0.0.1:$p"; break
    fi
  done
fi

if [[ -n "$PROXY" ]]; then
  export HTTPS_PROXY="$PROXY" HTTP_PROXY="$PROXY"
  echo "==> 使用代理 $PROXY"
fi

if [[ -n "${VERCEL_TOKEN:-}" ]]; then
  echo "==> 使用 VERCEL_TOKEN 部署"
  $CLI deploy --prod --yes --token "$VERCEL_TOKEN"
  exit $?
fi

if ! $CLI whoami 2>&1 | grep -q "Logged out"; then
  echo "==> 已登录：$($CLI whoami 2>&1 | tail -1)"
else
  echo "==> 未登录，开始登录流程（会在浏览器打开授权页）"
  $CLI login
fi

echo "==> 部署到生产环境"
$CLI deploy --prod --yes

echo
echo "==> 部署完成。下一步必须验证出口："
echo "    curl https://<你的域名>/api/health"
echo "    verdict 必须是 ok，否则所有 unexist 都是假阴性"

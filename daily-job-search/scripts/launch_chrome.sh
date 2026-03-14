#!/bin/bash
# launch_chrome.sh — 启动 CDP Chrome（独立 profile，不影响日常 Chrome）
# 首次使用需手动在 CDP Chrome 里登录各平台，之后登录态持久保留。

PORT=9222
PROFILE="$HOME/Library/Application Support/Google/Chrome"

# Already running?
if curl -s "http://localhost:$PORT/json/version" > /dev/null 2>&1; then
    echo "Chrome CDP already running on port $PORT"
    exit 0
fi

echo "Starting Chrome with --remote-debugging-port=$PORT ..."
/Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome \
    --remote-debugging-port="$PORT" \
    --user-data-dir="$PROFILE" &

# Wait for Chrome to start
for i in $(seq 1 10); do
    if curl -s "http://localhost:$PORT/json/version" > /dev/null 2>&1; then
        echo "Chrome CDP started on port $PORT"
        exit 0
    fi
    sleep 1
done

echo "Chrome failed to start after 10s"
exit 1

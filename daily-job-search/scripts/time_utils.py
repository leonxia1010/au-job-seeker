#!/usr/bin/env python3
"""
time_utils.py — 共用时间解析工具

两种用法：
  1. 作为模块导入：from time_utils import parse_time, within_max_days, get_now_sydney
  2. 作为 CLI 批量转换 JSON 文件中的 time 字段：
     python3 time_utils.py --convert /path/to/jobs.json
     （会读取 JSON 数组，把每条的 time_raw → time，并过滤掉 >5 天的，原地写回）
"""

import re
import sys
import os
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


def get_now_sydney() -> datetime:
    """获取当前悉尼时间"""
    return datetime.now(ZoneInfo("Australia/Sydney")).replace(tzinfo=None)


def parse_time(raw: str, now: datetime = None) -> str:
    """
    将平台原始时间字符串转换为 Sydney 时间字符串。

    - 小时级别 → YYYY-MM-DD HH:MM
    - 天/周级别 → YYYY-MM-DD
    - 月级别 → YYYY-MM-DD（>5天，会被 within_max_days 过滤）
    - 无法解析 → ""
    """
    if not raw:
        return ""
    if now is None:
        now = get_now_sydney()

    t = raw.strip().lower()

    # 分钟级别（Jora: "35m ago", LinkedIn: "3 minutes ago"）
    m = re.search(r'(\d+)\s*m(?:in(?:ute)?s?)?\b', t)
    if m and 'mo' not in t:  # 排除 "month"
        return (now - timedelta(minutes=int(m.group(1)))).strftime("%Y-%m-%d %H:%M")

    # 小时级别
    m = re.search(r'(\d+)\s*h', t)
    if m:
        return (now - timedelta(hours=int(m.group(1)))).strftime("%Y-%m-%d %H:%M")

    if any(x in t for x in ['just posted', 'just now', 'today', 'past 24', 'past day']):
        return now.strftime("%Y-%m-%d %H:%M")

    # 天级别
    if 'yesterday' in t:
        return (now - timedelta(days=1)).strftime("%Y-%m-%d")
    m = re.search(r'(\d+)\s*d', t)
    if m:
        return (now - timedelta(days=int(m.group(1)))).strftime("%Y-%m-%d")

    # 周级别
    m = re.search(r'(\d+)\s*w', t)
    if m:
        return (now - timedelta(weeks=int(m.group(1)))).strftime("%Y-%m-%d")

    # 月级别 → 返回日期让 within_max_days 过滤
    if re.search(r'\d+\s*mo', t) or 'month' in t:
        return (now - timedelta(days=30)).strftime("%Y-%m-%d")

    return ""


def within_max_days(time_str: str, now: datetime = None, max_days: int = 5) -> bool:
    """检查时间是否在 max_days 天以内。无时间信息默认保留。"""
    if not time_str:
        return True
    if now is None:
        now = get_now_sydney()
    try:
        fmt = "%Y-%m-%d %H:%M" if len(time_str) > 10 else "%Y-%m-%d"
        dt = datetime.strptime(time_str, fmt)
        return (now - dt).days <= max_days
    except Exception:
        return True


# ── CLI 模式：批量转换 JSON 中的 time_raw → time ──────────────────────────────
def convert_json_times(json_path: str):
    """
    读取 JSON 数组文件，将每条记录的 time_raw 字段转换为 time 字段，
    过滤掉超过5天的记录，原地写回。
    """
    now = get_now_sydney()

    with open(json_path, encoding='utf-8') as f:
        jobs = json.load(f)

    if not isinstance(jobs, list):
        print(f"[time_utils] 文件不是数组格式，跳过: {json_path}")
        return

    converted = []
    for job in jobs:
        raw = job.pop('time_raw', None)
        if raw is not None:
            job['time'] = parse_time(raw, now)
        if within_max_days(job.get('time', ''), now):
            converted.append(job)

    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(converted, f, ensure_ascii=False, indent=2)

    print(f"[time_utils] {json_path}: {len(jobs)} → {len(converted)} 条（过滤 >5天）")


if __name__ == '__main__':
    if '--convert' in sys.argv:
        idx = sys.argv.index('--convert')
        if idx + 1 < len(sys.argv):
            convert_json_times(sys.argv[idx + 1])
        else:
            print("用法: python3 time_utils.py --convert /path/to/jobs.json")
            sys.exit(1)
    else:
        # 测试模式
        now = get_now_sydney()
        tests = ["3h ago", "yesterday", "2d ago", "1w ago", "just posted", "2mo ago", ""]
        for t in tests:
            result = parse_time(t, now)
            ok = within_max_days(result, now)
            print(f"  '{t}' → '{result}' (within_5d: {ok})")

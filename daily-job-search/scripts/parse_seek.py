#!/usr/bin/env python3
"""
parse_seek.py — 合并 SEEK 预提取 JSON，转换时间，去重，输出 jobs_seek.json

用法：
  python3 parse_seek.py [--work-dir /path/to/work]
"""

import sys
import os

from parse_utils import detect_work_dir, load_extracted_files, dedup_and_add, write_jobs_output, write_empty_output

WORK = detect_work_dir()
TMP = os.path.join(WORK, 'tmp')

from time_utils import parse_time, within_max_days, get_now_sydney

NOW = get_now_sydney()
SEEK_BASE = "https://www.seek.com.au"


def main():
    print(f"[parse_seek] WORK={WORK}")
    print(f"[parse_seek] NOW_SYDNEY={NOW.strftime('%Y-%m-%dT%H:%M')}")

    file_data = load_extracted_files(TMP, 'seek')
    if not file_data:
        write_empty_output(TMP, 'jobs_seek.json', 'seek')
        return

    all_jobs = []
    global_seen = {}

    for n, fpath, items in file_data:
        added = 0
        for item in items[:15]:
            title = item.get('title', '').strip()
            company = item.get('company', '').strip()
            if not title:
                continue

            url = item.get('url', '')
            if url.startswith('/'):
                url = SEEK_BASE + url

            time_raw = item.get('time_raw', '')
            time_str = parse_time(time_raw, NOW)

            if time_str and not within_max_days(time_str, NOW):
                continue

            job = {
                'title': title, 'company': company,
                'loc': item.get('loc', ''), 'salary': item.get('salary', ''),
                'time': time_str, 'source': 'SEEK', 'url': url,
                'keyword': item.get('keyword', ''), 'intro': '',
            }

            if dedup_and_add(job, global_seen, all_jobs):
                added += 1

        print(f"  [{n}] {os.path.basename(fpath)} → {len(items)} 条输入，新增 {added} 条，累计 {len(all_jobs)} 条")

    write_jobs_output(all_jobs, TMP, 'jobs_seek.json', 'seek')


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""
parse_indeed.py — 合并 Indeed 预提取 JSON，构建完整 URL，去重，输出 jobs_indeed.json

用法：
  python3 parse_indeed.py [--work-dir /path/to/work]
"""

import os

from parse_utils import detect_work_dir, load_extracted_files, dedup_and_add, write_jobs_output, write_empty_output

WORK = detect_work_dir()
TMP = os.path.join(WORK, 'tmp')


def main():
    print(f"[parse_indeed] WORK={WORK}")

    file_data = load_extracted_files(TMP, 'indeed')
    if not file_data:
        write_empty_output(TMP, 'jobs_indeed.json', 'indeed')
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

            url_jk = item.get('url_jk', '')
            url = f"https://au.indeed.com/viewjob?jk={url_jk}" if url_jk else ''

            job = {
                'title': title, 'company': company,
                'loc': item.get('loc', ''), 'salary': item.get('salary', ''),
                'time': '', 'source': 'Indeed', 'url': url,
                'keyword': item.get('keyword', ''), 'intro': '',
            }

            if dedup_and_add(job, global_seen, all_jobs):
                added += 1

        print(f"  [{n}] {os.path.basename(fpath)} → {len(items)} 条输入，新增 {added} 条，累计 {len(all_jobs)} 条")

    write_jobs_output(all_jobs, TMP, 'jobs_indeed.json', 'indeed')


if __name__ == '__main__':
    main()

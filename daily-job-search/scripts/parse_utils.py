#!/usr/bin/env python3
"""
parse_utils.py — parse_*.py 共用的工具函数

提取自 4 个 parse 脚本中 100% 相同的代码：
  - detect_work_dir(): 路径检测
  - load_extracted_files(): glob + load JSON
  - dedup_and_add(): 按 (title, company) 去重，keyword 保留最长
  - write_jobs_output(): 写入 JSON + 打印统计
"""

import sys
import os
import json
import subprocess
import glob


def detect_work_dir():
    """从 --work-dir 参数或自动检测获取工作目录。"""
    for i, arg in enumerate(sys.argv[1:], 1):
        if arg == '--work-dir' and i < len(sys.argv):
            return sys.argv[i + 1]
    result = subprocess.run(
        ['bash', '-c', 'find /sessions/*/mnt -maxdepth 1 -name "daily job seeking" -type d 2>/dev/null | head -1'],
        capture_output=True, text=True
    )
    return result.stdout.strip()


def load_extracted_files(tmp_dir, platform_prefix):
    """
    加载 {platform_prefix}_extracted_*.json 文件。

    返回 [(filename_index, filepath, items)] 列表，按文件名排序。
    无文件时返回空列表。
    """
    pattern = os.path.join(tmp_dir, f'{platform_prefix}_extracted_*.json')
    files = sorted(glob.glob(pattern))
    results = []
    for fpath in files:
        basename = os.path.basename(fpath)
        n = basename.replace(f'{platform_prefix}_extracted_', '').replace('.json', '')
        with open(fpath, encoding='utf-8') as f:
            items = json.load(f)
        results.append((n, fpath, items))
    return results


def dedup_and_add(job, global_seen, all_jobs):
    """
    按 (title, company) 去重，keyword 保留最 niche（最长）。

    返回 True 如果是新增，False 如果是重复。
    """
    key = (job.get('title', '').lower(), job.get('company', '').lower())
    if key not in global_seen:
        global_seen[key] = len(all_jobs)
        all_jobs.append(job)
        return True
    else:
        existing_kw = all_jobs[global_seen[key]].get('keyword', '')
        if len(job.get('keyword', '')) > len(existing_kw):
            all_jobs[global_seen[key]]['keyword'] = job['keyword']
        return False


def write_jobs_output(jobs, tmp_dir, filename, platform_name):
    """写入 jobs JSON + 打印统计。"""
    out_path = os.path.join(tmp_dir, filename)
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(jobs, f, ensure_ascii=False, indent=2)
    print(f"\n\u2705 {filename} 写入完成，共 {len(jobs)} 条")
    print(f"   路径: {out_path}")


def write_empty_output(tmp_dir, filename, platform_name):
    """无输入文件时写入空数组。"""
    out_path = os.path.join(tmp_dir, filename)
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump([], f, ensure_ascii=False)
    print(f"[WARN] 未找到 {platform_name}_extracted_*.json，输出空数组")

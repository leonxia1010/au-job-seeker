#!/usr/bin/env python3
"""
merge_jobs.py — Step 5: 合并去重 + is_new + 分类 + preferred + Top5 + 写 job_data.json

用法:
  python3 merge_jobs.py --work-dir "/path/to/daily job seeking" --today 2026-03-07
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta

# ── 导入共用模块 ──────────────────────────────────────────────────────────────
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from time_utils import within_max_days
from profile_utils import (
    load_profile, build_category_matcher, build_company_checker,
    build_priority_scorer, get_direction_cats,
)


# ── 主逻辑 ────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description='合并4个来源职位数据，生成job_data.json')
    parser.add_argument('--work-dir', required=True, help='$WORK 路径（daily job seeking 文件夹）')
    parser.add_argument('--today',    required=True, help='今天日期 YYYY-MM-DD（悉尼时间）')
    args = parser.parse_args()

    WORK = args.work_dir
    TODAY = args.today
    TMP = os.path.join(WORK, 'tmp')

    today_dt  = datetime.strptime(TODAY, "%Y-%m-%d")

    # ── 加载 profile ────────────────────────────────────────────────────────
    profile_path = os.path.join(WORK, 'profile.json')
    profile = load_profile(profile_path)
    assign_cat = build_category_matcher(profile['categories'])
    is_preferred = build_company_checker(profile.get('preferred_companies', {}))
    pref_field = profile.get('preferred_companies', {}).get('field_name', 'preferred')
    priority_score = build_priority_scorer(profile.get('priority', {}), is_preferred, pref_field)
    direction_cats = get_direction_cats(profile['categories'])

    # ── 1. 加载 4 个来源 ──────────────────────────────────────────────────────
    all_jobs = []
    for fname in ['jobs_seek.json', 'jobs_jora.json', 'jobs_indeed.json', 'jobs_linkedin.json']:
        fpath = os.path.join(TMP, fname)
        try:
            with open(fpath, encoding='utf-8') as f:
                raw = json.load(f)
            data = raw.get('jobs', []) if isinstance(raw, dict) else raw
            meta = raw.get('_meta', {}) if isinstance(raw, dict) else {}
            for u in meta.get('urls_attempted', []):
                if u.get('status') != 'ok':
                    print(f"⚠️  {fname} URL 失败: {u.get('url')}")
            all_jobs += data
            print(f"加载 {len(data):3d} 条：{fname}")
        except FileNotFoundError:
            print(f"跳过（文件不存在）：{fname}")
        except Exception as e:
            print(f"跳过 {fname}: {e}")

    # ── 2. 过滤 5 天以外 ──────────────────────────────────────────────────────
    before = len(all_jobs)
    all_jobs = [j for j in all_jobs if within_max_days(j.get('time', ''), today_dt, max_days=5)]
    print(f"5天过滤：{before} → {len(all_jobs)}")

    # ── 3. 去重（title + company 小写，keyword 保留最 niche）──────────────────
    seen = {}  # key -> index in deduped
    deduped = []
    for j in all_jobs:
        key = (j.get('title', '').strip().lower(), j.get('company', '').strip().lower())
        if key == ('', ''):
            continue
        if key not in seen:
            seen[key] = len(deduped)
            deduped.append(j)
        else:
            # 同一职位多关键词/多来源 → 保留最 niche（最长）的 keyword
            existing_kw = deduped[seen[key]].get('keyword', '')
            new_kw = j.get('keyword', '')
            if len(new_kw) > len(existing_kw):
                deduped[seen[key]]['keyword'] = new_kw
    print(f"去重后：{len(deduped)} 个职位")

    # ── 4. 与 master 对比，标记 is_new ────────────────────────────────────────
    master_sheets = [d['master_sheet'] for d in profile.get('directions', [])]
    existing_keys = set()
    master_path = os.path.join(WORK, 'job-search-master.xlsx')
    if os.path.exists(master_path):
        try:
            import pandas as pd
            for sheet in master_sheets:
                try:
                    df = pd.read_excel(master_path, sheet_name=sheet)
                    for _, row in df.iterrows():
                        k = (str(row.get('职位名称', '')).strip().lower(),
                             str(row.get('公司', '')).strip().lower())
                        existing_keys.add(k)
                except Exception:
                    pass
            print(f"Master 已有 {len(existing_keys)} 条历史记录")
        except ImportError:
            print("⚠️  pandas 未安装，跳过 master 对比（所有职位标为 is_new=True）")
    else:
        print("首次运行，无 master 文件（所有职位标为 is_new=True）")

    for j in deduped:
        key = (j.get('title', '').strip().lower(), j.get('company', '').strip().lower())
        j['is_new'] = key not in existing_keys

    new_count = sum(1 for j in deduped if j['is_new'])
    print(f"新职位：{new_count} 个")

    # ── 5. 分类 + preferred 标注（由 profile.json 驱动）─────────────────────
    for j in deduped:
        if not j.get('cat'):
            cat_name, _ = assign_cat(j.get('title', ''))
            j['cat'] = cat_name
        if pref_field not in j:
            j[pref_field] = is_preferred(j.get('company', ''))

    # ── 6. 按 direction 动态分组（完全由 profile.json 驱动）────────────────
    directions = profile.get('directions', [])
    job_groups = {}
    assigned = set()
    for d in directions:
        did = d['id']
        cats = direction_cats.get(did, set())
        group = [j for j in deduped if j.get('cat') in cats]
        job_groups[did] = group
        assigned.update(id(j) for j in group)
    # 未匹配任何 direction 的归入第一个 direction（兜底）
    if directions:
        fallback_id = directions[0]['id']
        for j in deduped:
            if id(j) not in assigned:
                job_groups[fallback_id].append(j)

    # ── 7. Top5（reason 字段由主 Agent 事后填写）─────────────────────────────
    seen_co = set()
    top5 = []
    for j in sorted(deduped, key=priority_score, reverse=True):
        co = j.get('company', '').strip().lower()
        if co and co in seen_co:
            continue
        seen_co.add(co)
        top5.append({**j, 'rank': len(top5) + 1, 'reason': ''})
        if len(top5) == 5:
            break

    # ── 8. 写 job_data.json ──────────────────────────────────────────────────
    job_data = {**job_groups, "top5": top5}
    out_path = os.path.join(TMP, 'job_data.json')
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(job_data, f, ensure_ascii=False, indent=2)

    parts = ' | '.join(f"{d['label']} {len(job_groups.get(d['id'], []))} 条" for d in directions)
    print(f"✅ job_data.json 写入完成")
    print(f"   {parts} | Top5 {len(top5)} 条")


if __name__ == '__main__':
    main()

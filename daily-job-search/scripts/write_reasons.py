#!/usr/bin/env python3
"""
write_reasons.py — 将 AI 生成的 Top5 reason 写入 job_data.json

用法：
  python3 write_reasons.py /path/to/job_data.json '["理由1","理由2","理由3","理由4","理由5"]'

参数：
  1. job_data.json 路径
  2. JSON 数组字符串，包含 5 条理由（顺序对应 rank 1~5）

功能：
  - 读取 job_data.json
  - 将 reasons[i] 写入 top5[i]["reason"]
  - 如果 reasons 数量少于 top5 数量，多余的 top5 条目 reason 留空
  - 回写 job_data.json
"""
import json
import sys
import os


def main():
    if len(sys.argv) < 3:
        print("用法: python3 write_reasons.py <job_data.json> '<reasons_json_array>'")
        print('示例: python3 write_reasons.py data.json \'["理由1","理由2","理由3","理由4","理由5"]\'')
        sys.exit(1)

    data_path = sys.argv[1]
    reasons_str = sys.argv[2]

    # 解析 reasons
    try:
        reasons = json.loads(reasons_str)
    except json.JSONDecodeError as e:
        print(f"[ERROR] reasons JSON 解析失败: {e}")
        sys.exit(1)

    if not isinstance(reasons, list):
        print("[ERROR] reasons 必须是 JSON 数组")
        sys.exit(1)

    # 读取 job_data.json
    if not os.path.exists(data_path):
        print(f"[ERROR] 文件不存在: {data_path}")
        sys.exit(1)

    with open(data_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    top5 = data.get('top5', [])
    if not top5:
        print("[WARN] top5 为空，无需写入 reason")
        return

    # 写入 reason
    for i, job in enumerate(top5):
        if i < len(reasons):
            job['reason'] = reasons[i]
        else:
            print(f"[WARN] reasons 只有 {len(reasons)} 条，top5[{i}] reason 留空")

    # 回写
    with open(data_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"[OK] 已将 {min(len(reasons), len(top5))} 条 reason 写入 {data_path}")
    for i, job in enumerate(top5):
        print(f"  rank {job.get('rank', i+1)}: {job.get('reason', '')[:50]}")


if __name__ == '__main__':
    main()

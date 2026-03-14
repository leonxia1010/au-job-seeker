#!/usr/bin/env python3
"""
validate_jora.py — 验证 Jora 子 Agent 输出的数据真实性

由主 Agent 在 Jora 子 Agent 返回后强制执行。
如果数据不通过验证，原地覆写为空数组 []。

用法：
  python3 validate_jora.py <json_file_path>
  python3 validate_jora.py /path/to/tmp/jobs_browser_2.json
"""

import json
import re
import sys
import os

# ── 真实公司名信号词 ──────────────────────────────────────────────────────────
REAL_COMPANY_SIGNALS = [
    r'\bpty\b', r'\bltd\b', r'\binc\b', r'\bgroup\b', r'\bglobal\b',
    r'\baustralia\b', r'\brecruit\b', r'\bstaffing\b', r'\bconsult\b',
    r'\bservices\b', r'\bsolutions\b', r'\bagency\b',
    r'\bmedia\b', r'\bhealth\b', r'\bfinance\b', r'\bfinancial\b',
    r'\btech\b', r'\bsoftware\b', r'\bbank\b', r'\bclinic\b',
    r'\buniversity\b', r'\bacademy\b', r'\beducation\b',
    r'\bretail\b', r'\bfashion\b', r'\bfood\b', r'\btravel\b',
    r'\btourism\b', r'\binsurance\b', r'\bproperty\b',
]

# ── 已知假公司名模式（来自历史记录）────────────────────────────────────────────
FAKE_SIGNALS = [
    r'^digital marketing pro$',
    r'^performance marketing ltd$',
    r'^creative agency group$',
    r'^tech innovations sydney$',
    r'^content studios australia$',
    r'^brand strategy co$',
    r'^social media marketing pro$',
    r'^data driven marketing$',
    r'^marketing solutions group$',
    r'^media agency australia$',
    r'^ecommerce solutions sydney$',
    r'^web development studio$',
    r'^startup hub sydney$',
    r'^innovation labs australia$',
    # 通用泛化模式：[形容词] + [行业] + [地名/后缀]
    r'^[a-z]+ (marketing|digital|tech|media|agency|consulting) (pro|ltd|co|group|sydney|australia)$',
]


def looks_real(company: str) -> bool:
    """判断公司名是否看起来真实"""
    c = company.strip().lower()
    if not c:
        return False

    # 明显假名 → 不通过
    for pat in FAKE_SIGNALS:
        if re.search(pat, c):
            return False

    # 包含真实信号词 → 通过
    for pat in REAL_COMPANY_SIGNALS:
        if re.search(pat, c):
            return True

    # 至少 2 个词且不在黑名单 → 视为通过（多数真实公司名 ≥2 词）
    if len(c.split()) >= 2:
        return True

    # 单词公司名（如 "Yellowbox"、"Sharetea"）也视为通过
    # 单词且全小写 + 看起来像品牌名
    if len(c) >= 3 and c.isalpha():
        return True

    return False


def validate(file_path: str) -> bool:
    """
    验证 JSON 文件中的职位数据。
    返回 True = 数据有效，False = 数据无效（已覆写为空数组）
    """
    # 读取文件
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            jobs = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        print(f"[VALIDATE] 文件无法读取: {e}")
        return False

    # 空数组是合法的（子 Agent 声明无结果）
    if not jobs:
        print("[VALIDATE] 文件为空数组，视为合法（无结果）")
        return True

    if not isinstance(jobs, list):
        print(f"[VALIDATE] 文件格式错误（非数组），覆写为 []")
        _overwrite_empty(file_path)
        return False

    # 提取所有非空公司名
    companies = [j.get('company', '') for j in jobs if j.get('company', '').strip()]

    # 检查 1：有公司名的比例（至少 50% 的条目应该有公司名）
    company_ratio = len(companies) / len(jobs) if jobs else 0
    print(f"[VALIDATE] 有公司名比例: {company_ratio:.0%} ({len(companies)}/{len(jobs)})")
    if company_ratio < 0.3:
        print(f"[VALIDATE] ❌ 公司名覆盖率过低 ({company_ratio:.0%} < 30%)，判定无效")
        _overwrite_empty(file_path)
        return False

    # 检查 2：真实公司名比例
    if companies:
        real_count = sum(1 for c in companies if looks_real(c))
        real_ratio = real_count / len(companies)
        print(f"[VALIDATE] 真实公司名比例: {real_ratio:.0%} ({real_count}/{len(companies)})")

        if real_ratio < 0.4:
            print(f"[VALIDATE] ❌ 真实公司名比例过低 ({real_ratio:.0%} < 40%)，判定为模拟数据")
            _overwrite_empty(file_path)
            return False

    # 检查 3：公司名多样性（如果全部是同一个公司，也不对）
    unique_companies = set(c.strip().lower() for c in companies)
    if len(unique_companies) < min(3, len(companies)):
        print(f"[VALIDATE] ⚠️ 公司名多样性不足（{len(unique_companies)} 家），可能有问题但不覆写")

    # 检查 4：是否有 is_new 字段（子 Agent 不应设置）
    has_is_new = sum(1 for j in jobs if 'is_new' in j)
    if has_is_new > 0:
        print(f"[VALIDATE] ⚠️ 发现 {has_is_new} 条含 is_new 字段（将在 Step 3 由主 Agent 覆写）")

    print(f"[VALIDATE] ✅ 数据有效: {len(jobs)} 条职位")
    return True


def _overwrite_empty(file_path: str):
    """覆写文件为空数组"""
    try:
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump([], f)
        print(f"[VALIDATE] 已覆写为空数组: {file_path}")
    except PermissionError:
        # 如果 /tmp 文件无法写入，尝试在同目录创建 .invalid 标记
        print(f"[VALIDATE] 无法覆写 {file_path}（权限不足），创建 .invalid 标记")
        try:
            invalid_path = file_path + ".invalid"
            with open(invalid_path, 'w') as f:
                f.write("data_invalidated")
        except Exception:
            pass


def main():
    if len(sys.argv) < 2:
        print("用法: python3 validate_jora.py <json_file_path>")
        sys.exit(1)

    file_path = sys.argv[1]
    valid = validate(file_path)
    sys.exit(0 if valid else 1)


if __name__ == "__main__":
    main()

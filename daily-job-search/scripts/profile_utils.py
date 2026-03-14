#!/usr/bin/env python3
"""
profile_utils.py — profile.json 加载与匹配工具

merge_jobs.py / generate_excel.py 共用。
profile.json 不存在时用内置默认值兜底。
"""

import json
import os
import re


# ── 默认 profile（兜底，与 profile.json 结构一致）─────────────────────────────

_DEFAULT_PROFILE = {
    "name": "User",
    "background": "",
    "report_title": "每日职位搜索报告",
    "subtitle": "{directions} · {location} + Remote · {preferred_icon}=有{preferred_label}业务 · 🆕=今日新增",
    "directions": [
        {"id": "general", "label": "职位", "icon": "📋", "master_sheet": "全部职位"},
    ],
    "categories": [
        {"name": "Other", "direction": "general", "default": True, "color": "E8DAEF"},
    ],
    "preferred_companies": {
        "label": "偏好公司", "icon": "⭐", "field_name": "preferred",
        "keywords": [],
    },
    "priority": {
        "preferred_company": 100,
        "title_bonuses": [
            {"patterns": ["bilingual", "mandarin", "chinese"], "score": 80},
            {"patterns": ["manager", "director", "head", "lead"], "score": 60},
        ],
        "category_bonuses": {"Junior Dev": 40, "Marketing Tech": 30},
        "new_job": 20,
    },
}


def load_profile(profile_path=None):
    """加载 profile.json。不存在则返回内置默认值 + 打印警告。"""
    if profile_path and os.path.exists(profile_path):
        with open(profile_path, encoding='utf-8') as f:
            return json.load(f)
    if profile_path:
        print(f"[WARN] profile.json 不存在: {profile_path}，使用内置默认值")
    return _DEFAULT_PROFILE.copy()


def build_category_matcher(categories):
    """
    从 categories 配置构建分类函数。

    返回 assign_cat(title) -> (cat_name, direction_id)
    三种匹配模式（顺序 = 优先级）：
      - patterns: 子字符串 any-of
      - match_all: 多组 AND（每组至少命中一个）
      - patterns_regex: 正则
      - default: true → 兜底
    """
    compiled = []
    default_cat = ("Other", "general")

    for cat in categories:
        name = cat["name"]
        direction = cat.get("direction", "general")

        if cat.get("default"):
            default_cat = (name, direction)
            continue

        if "patterns" in cat:
            compiled.append(("patterns", cat["patterns"], name, direction))
        elif "match_all" in cat:
            compiled.append(("match_all", cat["match_all"], name, direction))
        elif "patterns_regex" in cat:
            compiled.append(("regex", re.compile(cat["patterns_regex"], re.IGNORECASE), name, direction))

    def assign_cat(title):
        t = title.lower()
        for mode, data, name, direction in compiled:
            if mode == "patterns":
                if any(p in t for p in data):
                    return name, direction
            elif mode == "match_all":
                if all(any(kw in t for kw in group) for group in data):
                    return name, direction
            elif mode == "regex":
                if data.search(t):
                    return name, direction
        return default_cat

    return assign_cat


def build_company_checker(preferred_companies):
    """从 preferred_companies 配置构建检查函数。返回 is_preferred(company) -> bool"""
    keywords = set(preferred_companies.get("keywords", []))

    def is_preferred(company):
        co = company.lower()
        return any(kw in co for kw in keywords)

    return is_preferred


def build_priority_scorer(priority_config, company_checker=None, pref_field="preferred"):
    """从 priority 配置构建评分函数。返回 score(job) -> int"""
    pref_score = priority_config.get("preferred_company", 100)
    title_bonuses = priority_config.get("title_bonuses", [])
    cat_bonuses = priority_config.get("category_bonuses", {})
    new_score = priority_config.get("new_job", 20)

    def score(job):
        s = 0
        if company_checker and company_checker(job.get("company", "")):
            s += pref_score
        elif job.get(pref_field):
            s += pref_score
        t = job.get("title", "").lower()
        for bonus in title_bonuses:
            if any(p in t for p in bonus["patterns"]):
                s += bonus["score"]
        cat = job.get("cat", "")
        if cat in cat_bonuses:
            s += cat_bonuses[cat]
        if job.get("is_new"):
            s += new_score
        return s

    return score


def get_cat_colors(categories):
    """从 categories 提取 {cat_name: color_hex} 映射。"""
    return {cat["name"]: cat["color"] for cat in categories if "color" in cat}


def get_direction_cats(categories):
    """返回 {direction_id: set(cat_names)}，用于分 sheet。"""
    result = {}
    for cat in categories:
        d = cat.get("direction", "marketing")
        result.setdefault(d, set()).add(cat["name"])
    return result


def get_preferred_field(profile):
    """返回 (field_name, icon, label) 用于 Excel 显示。"""
    pref = profile.get("preferred_companies", {})
    return (
        pref.get("field_name", "preferred"),
        pref.get("icon", "⭐"),
        pref.get("label", "偏好公司"),
    )

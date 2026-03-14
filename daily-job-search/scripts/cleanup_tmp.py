#!/usr/bin/env python3
"""
cleanup_tmp.py — 清理 $WORK/tmp/ 下所有临时文件

用法：
  python3 cleanup_tmp.py --work-dir "$WORK"
  python3 cleanup_tmp.py --work-dir "$WORK" --dry-run

安全原则：
  1. 范围制：清除 tmp/ 下所有 .json/.txt/.invalid 文件（含昨天残留）
  2. 黑名单保护：禁止删除脚本、Excel、master 等重要文件
  3. 目录限制：只允许删除 tmp/ 目录内的文件
  4. 软失败：PermissionError 或文件不存在均静默跳过，不中断流程
  5. 审计日志：打印每个文件的处理结果，便于排查
"""

import os
import sys
import glob
import logging

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger(__name__)

# ── 动态计算 tmp 目录（通过 --work-dir 参数传入）─────────────────────────────
def _find_work_dir():
    for i, arg in enumerate(sys.argv[1:], 1):
        if arg == '--work-dir' and i < len(sys.argv) - 1:
            return sys.argv[i + 1]
    # fallback: 从脚本位置向上 4 级（scripts → daily-job-search → skills → .claude → $WORK）
    d = os.path.dirname(os.path.abspath(__file__))
    for _ in range(4):
        d = os.path.dirname(d)
    return d

_TMP_DIR = os.path.join(_find_work_dir(), "tmp")

# ── tmp 目录下所有临时文件（含昨天残留）──────────────────────────────────────
_TMP_PATTERNS = ["*.json", "*.txt", "*.invalid"]

# 构建完整路径模式
WHITELIST_PATTERNS = [os.path.join(_TMP_DIR, p) for p in _TMP_PATTERNS]

# ── 安全规则 ────────────────────────────────────────────────────────────────────
ALLOWED_PREFIXES = ("/Users/",)
ALLOWED_EXTENSIONS = (".json", ".txt", ".invalid")

# 绝对禁止删除的路径（双重保险）
FORBIDDEN_SUBSTRINGS = [
    "job-search-master",     # master 汇总文件
    "job-search-20",         # 日报 Excel
    "generate_excel",        # 脚本文件
    "validate_jora",         # 验证脚本
    "cleanup_tmp",           # 本脚本自身
    "SKILL.md",
    ".xlsx",                 # 所有 Excel 文件
    ".py",                   # 所有 Python 脚本（仅 .json 应被清理）
]


def is_safe_to_delete(path: str) -> tuple[bool, str]:
    """返回 (是否安全, 原因说明)"""
    abs_path = os.path.realpath(path)  # 解析符号链接

    # 1. 目录白名单
    if not any(abs_path.startswith(p) for p in ALLOWED_PREFIXES):
        return False, f"路径不在允许目录内: {abs_path}"

    # 2. 扩展名白名单
    if not any(abs_path.endswith(ext) for ext in ALLOWED_EXTENSIONS):
        return False, f"扩展名不允许删除: {abs_path}"

    # 3. 黑名单关键词（防止误删重要文件）
    for keyword in FORBIDDEN_SUBSTRINGS:
        if keyword.lower() in abs_path.lower():
            return False, f"路径包含禁止关键词 '{keyword}': {abs_path}"

    # 4. 不能是目录
    if os.path.isdir(abs_path):
        return False, f"目标是目录，不允许删除: {abs_path}"

    return True, "OK"


def cleanup(dry_run: bool = False) -> dict:
    results = {"deleted": [], "skipped_permission": [], "skipped_safety": [], "not_found": [], "errors": []}

    # 展开所有白名单 glob
    candidates = []
    for pattern in WHITELIST_PATTERNS:
        expanded = glob.glob(pattern)
        if expanded:
            candidates.extend(expanded)
        else:
            # 文件不存在也收进来，后面统一报告
            candidates.append(pattern)

    # 去重
    candidates = list(dict.fromkeys(candidates))

    for path in candidates:
        # 文件不存在
        if not os.path.exists(path):
            results["not_found"].append(path)
            continue

        # 安全检查
        safe, reason = is_safe_to_delete(path)
        if not safe:
            log.warning(f"[SKIP-SAFETY] {reason}")
            results["skipped_safety"].append(path)
            continue

        # 执行删除
        if dry_run:
            log.info(f"[DRY-RUN] 将删除: {path}")
            results["deleted"].append(path)
        else:
            try:
                os.remove(path)
                log.info(f"[DELETED] {path}")
                results["deleted"].append(path)
            except PermissionError:
                log.warning(f"[SKIP-PERM] 无权限删除（可能属于其他进程）: {path}")
                results["skipped_permission"].append(path)
            except FileNotFoundError:
                results["not_found"].append(path)
            except Exception as e:
                log.error(f"[ERROR] 删除失败 {path}: {e}")
                results["errors"].append(f"{path}: {e}")

    return results


def main():
    dry_run = "--dry-run" in sys.argv

    if dry_run:
        log.info("=== 预演模式（不实际删除）===")
    else:
        log.info("=== 清理临时文件 ===")

    results = cleanup(dry_run=dry_run)

    log.info("")
    log.info(f"  删除成功：{len(results['deleted'])} 个")
    log.info(f"  权限不足（跳过）：{len(results['skipped_permission'])} 个")
    log.info(f"  安全检查拦截：{len(results['skipped_safety'])} 个")
    log.info(f"  文件不存在：{len(results['not_found'])} 个")

    if results["errors"]:
        log.error(f"  错误：{len(results['errors'])} 个")
        for e in results["errors"]:
            log.error(f"    {e}")

    # 有错误时返回非零退出码，但不因为"跳过"而失败
    sys.exit(1 if results["errors"] else 0)


if __name__ == "__main__":
    main()

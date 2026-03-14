**Think from first principles. Do not assume I always know exactly what I want or how to get it. Be deliberate: start from the underlying need and core problem.**

- **If the motivation or goal is unclear**, pause and discuss with me before proceeding.
- **If the goal is clear but the path is not the most direct**, tell me — and suggest a better approach.

Do not default to executing what I literally asked for. Always reason from the root problem first.

# 项目概要

每日职位搜索自动化 pipeline。4 个平台（SEEK/Jora/Indeed/LinkedIn）通过 Playwright CDP 连接 Chrome 抓取（每平台独立进程） → 预置 Python 脚本解析/合并/去重 → Excel 日报 + master 汇总。

核心技能文件：`.claude/skills/daily-job-search/SKILL.md`（完整 pipeline 定义，Step 0~7）。

## 目录结构

```
$WORK/                                      (daily job seeking/)
├── profile.json                            ← 用户配置
├── keywords.json                           ← 搜索关键词配置
├── tmp/                                    ← 运行时临时数据
├── daily/                                  ← 日报输出目录
│   └── job-search-YYYY-MM-DD.xlsx          ← 日报
├── job-search-master.xlsx                  ← master 汇总
└── .claude/skills/daily-job-search/        ← skill（纯代码）
    ├── SKILL.md
    └── scripts/                            ← 所有 Python/Shell 脚本
```

## 关键架构决策

- **Playwright CDP 抓取**：`scrape_all.py --platform <平台> [--keyword "..."]` 每平台独立进程，互不影响
- **配置解耦**：`$WORK/keywords.json` 按 direction 分组管理关键词 + 地点；`$WORK/profile.json` 管理用户画像/分类规则/偏好/优先级。换人用只需改这两个 JSON
- **预置脚本**：所有解析/合并逻辑在 `.claude/skills/daily-job-search/scripts/` 预置，Agent 只调用不临时写
- **JS 代码内嵌在 scrape_all.py**：与之前 SKILL.md 中的 JS 完全一致
- **keyword 去重**：同一职位被多个关键词搜到时，保留最 niche（最长）的 keyword
- **日报只含新职位**：`generate_excel.py` 日报只写 `is_new=True` 的去重后新职位，master 用全量
- **Excel 配置动态化**：`generate_excel.py` 从 `profile.json` 读分类颜色/preferred 字段/direction 配置，从 `keywords.json` 动态生成链接和配置 sheet（按 direction 分组）
- **共享模块**：`parse_utils.py` 提取 4 个 parse 脚本的共用逻辑；`profile_utils.py` 提供 profile.json 读取和匹配工具

## 脚本清单（`.claude/skills/daily-job-search/scripts/`）

| 脚本 | 功能 |
|------|------|
| `scrape_all.py` | Playwright CDP 抓取（`--platform seek/jora/indeed/linkedin [--keyword "..."]`） |
| `launch_chrome.sh` | Chrome CDP 启动脚本（PROFILE 路径由 Step 0/7 切换） |
| `parse_utils.py` | parse 脚本共享工具（detect_work_dir / dedup / glob+load / 输出写入） |
| `profile_utils.py` | profile.json 加载 + 分类匹配器 + 优先级评分器 + 颜色映射 |
| `parse_seek.py` / `parse_jora.py` / `parse_indeed.py` / `parse_linkedin.py` | 各平台 extracted JSON → 统一 jobs JSON（调用 parse_utils 共享逻辑） |
| `time_utils.py` | 时间解析（相对→绝对）、5 天过滤、Sydney 时区 |
| `merge_jobs.py` | 4 源合并去重 + is_new + 分类 + preferred 标注 + Top5（profile.json 驱动） |
| `generate_excel.py` | 生成日报 Excel + 更新 master 汇总（profile.json 驱动） |
| `write_reasons.py` | Top5 理由写入 |
| `cleanup_tmp.py` | 清理 tmp/ 下所有临时文件（含昨天残留，需 `--work-dir`） |

## 用户配置文件（`$WORK/` 根目录）

| 文件 | 功能 |
|------|------|
| `profile.json` | 用户画像 + 分类规则 + 偏好公司 + 优先级权重（换人只改这个） |
| `keywords.json` | 搜索配置：按 direction 分组的关键词 + 地点（兼容旧 flat 结构） |

## 开发规范

- 修改脚本后必须用现有 tmp 数据或构造测试数据验证，**测试通过才准 commit**
- Chrome CDP：Step 0 检查 `launch_chrome.sh` PROFILE 路径改为 `~/chrome-debug-profile` 再启动，Step 7 改回默认路径
- CDP Chrome 使用独立 profile 目录，可以和日常 Chrome 同时运行，不冲突
- 首次使用需在 CDP Chrome 里手动登录各平台，登录态持久保留
- 环境依赖：Python 3.10+、playwright、openpyxl、pandas、Chrome；Step 0 前置自动检测，缺失则询问用户后安装
- LinkedIn 3 步 scroll 由 `scrape_all.py` 自动处理，需前台 tab
- Indeed 列表页无时间字段，time 留空是正常行为
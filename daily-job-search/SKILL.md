---
name: daily-job-search
version: 1.0.0
description: "每日职位搜索自动化。Playwright+CDP连接用户Chrome，4个独立bash调用分别抓取SEEK/Jora/Indeed/LinkedIn（进程级隔离），预置Python脚本解析/合并/去重，Excel日报+master汇总。当用户说'跑职位搜索'、'搜索工作'、'job search'、'跑一次'、'手动跑'，或定时任务触发时使用此技能。"
---

# Daily Job Search — 每日职位搜索

## 概述

| 平台 | 方式 | 原因 |
|------|------|------|
| SEEK | `scrape_all.py --platform seek [--keyword "..."]` + `parse_seek.py` | 独立进程，零context消耗 |
| Jora | `scrape_all.py --platform jora [--keyword "..."]` + `parse_jora.py` | 同上 |
| Indeed | `scrape_all.py --platform indeed [--keyword "..."]` + `parse_indeed.py` | 同上；模拟人类搜索，最后跑 |
| LinkedIn | `scrape_all.py --platform linkedin [--keyword "..."]` + `parse_linkedin.py` | 同上；自动3步scroll |

> `--keyword` 可选：只抓该关键词对应的 URL（如 `--keyword "digital marketing"`），不传则跑全部关键词（`common` + `platform[平台]`）。

---

## NEVER（铁律）

- **禁止临时写脚本** — `scripts/` 已预置所有解析/合并/生成逻辑，临时脚本会绕过去重、缓存、schema 校验等机制
- **禁止 `python3 -c` 写入 reason** — `write_reasons.py` 有 schema 校验和 backup，绕过它会丢数据或写坏 JSON 结构
- **禁止抓详情页** — 列表页信息已够，抓详情页触发反爬概率翻倍，得不偿失
- **禁止 Step 1-4 设 is_new** — 只有 Step 5 `merge_jobs.py` 比对 master 后才知道新不新，提前设 = 逻辑错误
- **禁止改变平台执行顺序** — LinkedIn 先跑（需前台 tab 时窗口未被占用），Indeed 最后跑（Cloudflare 最严，需用户手动过验证）
- **禁止跳过 Step 7 的 PROFILE 恢复** — 不改回默认路径 → 下次用户开 Chrome 会用 debug profile，历史记录/扩展全没了

---

## Step 0：初始化

### 设置工作目录

```bash
WORK="/Users/leon.xia/Documents/ObsidianVaults/job-seeking/daily job seeking"
SCRIPTS="$WORK/.claude/skills/daily-job-search/scripts"
echo "WORK=$WORK"
```

### 用户配置检测（第一步）

**先单独运行这一条，看输出结果再决定下一步**：
```bash
ls "$WORK/profile.json" "$WORK/keywords.json" 2>&1
```

- 两个文件都存在 → 跳到「环境检测」继续
- 任一文件缺失 → 进入下方 Onboarding 流程，完成后再继续

#### Onboarding 流程

1. 询问用户是否有简历可以提供（PDF/DOCX/文本均可）；如有，读取简历提取背景信息；如无，通过对话了解（职业经历、技能、求职方向、偏好公司、目标城市）
2. 整理后**用自然语言展示给用户确认**："基于你的信息，我理解你的方向是 X，会搜索这些关键词：[列表]，分类规则是 [列表]，偏好公司是 [列表]"
   - 每个 direction 建议 7-8 个搜索关键词，混合宽泛词和精准词
3. **用户确认后**，从模板复制并填充两个配置文件：
   ```bash
   cp "$WORK/.claude/skills/daily-job-search/profile.template.json" "$WORK/profile.json"
   cp "$WORK/.claude/skills/daily-job-search/keywords.template.json" "$WORK/keywords.json"
   ```
   然后用 Edit 工具将确认过的内容写入
4. 两个配置文件都就绪后继续下一步

---

### 环境检测（第二步，配置就绪后才执行）

> 检测：python3、pip、playwright（含 chromium）、openpyxl、pandas、Chrome。缺失则**告知用户并获得确认后**安装，不要静默安装。所有检测通过后才继续。

```bash
TODAY=$(TZ="Australia/Sydney" date +%Y-%m-%d)
NOW_SYDNEY=$(TZ="Australia/Sydney" date +"%Y-%m-%dT%H:%M")
echo "WORK=$WORK, TODAY=$TODAY, NOW=$NOW_SYDNEY"
mkdir -p "$WORK/tmp" "$WORK/daily"
# 清理上次残留的 tmp JSON（防止旧数据混入）
python3 "$SCRIPTS/cleanup_tmp.py" --work-dir "$WORK"
ls "$WORK/job-search-master.xlsx" 2>/dev/null && echo "Master存在" || echo "首次运行"

# 检查 launch_chrome.sh 的 PROFILE 路径，确保是 debug profile
# 如果不是 $HOME/chrome-debug-profile，先改成它再启动
grep -q 'PROFILE="\$HOME/chrome-debug-profile"' "$SCRIPTS/launch_chrome.sh" \
  || sed -i '' 's|^PROFILE=.*|PROFILE="$HOME/chrome-debug-profile"|' "$SCRIPTS/launch_chrome.sh"
if ! curl -s "http://localhost:9222/json/version" > /dev/null 2>&1; then
  bash "$SCRIPTS/launch_chrome.sh"
fi
```

---

## Steps 1-4：Playwright CDP 抓取（每平台独立）

### 防封号原则

- **SEEK/Jora/LinkedIn：每次 navigate 后 wait 10~13 秒**（随机延迟），Cloudflare 检测 + 自动等待
- **Indeed：模拟人类搜索行为**（导航首页 → 打字输入关键词 → 点搜索 → 随机浏览），不直接 goto 搜索结果 URL
- **不抓详情页**（列表页信息已足够）
- **每个搜索URL最多取15条**，不翻页
- **navigate 超时（60s）属正常现象**，直接跳过该URL，继续下一个
- **Cloudflare challenge 自动处理**：检测 title 含 "Just a moment"，等待最多 30s 自动通过（real Chrome 指纹高通过率）

### 执行抓取

> 每个平台独立进程，互不影响。Indeed 崩了不影响 SEEK；某平台失败只需重跑该平台。
> 断点续传：平台级（extracted 文件数 ≥ 关键词数则跳过）+ URL 级（单个 extracted 已存在则跳过）。
> CDP Chrome 窗口抓取期间别手动操作，Playwright 在控制页面。

**4 个独立调用，Indeed 最后跑**：
```bash
# 1. LinkedIn 先跑（需前台 tab）
python3 "$SCRIPTS/scrape_all.py" --work-dir "$WORK" --platform linkedin
# 2. SEEK / Jora
python3 "$SCRIPTS/scrape_all.py" --work-dir "$WORK" --platform seek
python3 "$SCRIPTS/scrape_all.py" --work-dir "$WORK" --platform jora
```

> **Indeed 最后跑，跑之前必须暂停**：
> 1. 上面 3 个平台跑完后，**停下来告诉用户**：
>    "请在 Chrome 中手动打开 https://au.indeed.com ，通过 Cloudflare 验证（看到首页即可），然后告诉我继续。"
> 2. **等用户确认后**再执行：
> ```bash
> python3 "$SCRIPTS/scrape_all.py" --work-dir "$WORK" --platform indeed
> ```
> 用户手动过一次 Cloudflare → cookie 保存在 Chrome profile → 自动化抓取成功率大幅提升。

> - **某平台失败**：只需重跑 `--platform <那个平台>`，已完成的不受影响
> - **断点续传**：每个平台独立检查 extracted 文件数，已抓完自动跳过
> - 每个调用独立 CDP 连接 → 独立断开，进程级隔离

### 运行 parse 脚本

```bash
python3 "$SCRIPTS/parse_seek.py" --work-dir "$WORK"
python3 "$SCRIPTS/parse_jora.py" --work-dir "$WORK"
python3 "$SCRIPTS/parse_indeed.py" --work-dir "$WORK"
python3 "$SCRIPTS/parse_linkedin.py" --work-dir "$WORK"
```

然后运行 Jora 验证脚本：
```bash
python3 "$SCRIPTS/validate_jora.py" "$WORK/tmp/jobs_jora.json"
```
> 验证失败会自动覆写为 `[]`，不影响后续流程。

### Step 1：SEEK

> 由 `scrape_all.py` 自动完成抓取，`parse_seek.py` 解析。

**搜索 URL**（从 `keywords.json` 动态生成，每个取前 15 条）：
- 模板：`https://www.seek.com.au/{keyword-slug}-jobs/in-{seek_location}?sortmode=ListedDate`
- 关键词 = 所有 directions 的 `common` + 各 direction 的 `platform.seek`

> `parse_seek.py` 读取所有 `seek_extracted_*.json`，执行：
> - 相对 URL 补全 → `https://www.seek.com.au/job/xxx`
> - time_raw → time：调用 `time_utils.py` 转换，超5天过滤
> - 补充 source："SEEK"，intro：""
> - 按 (title, company) 去重，keyword 保留最 niche（最长）的
> 输出 `$WORK/tmp/jobs_seek.json`

### Step 2：Jora

> 由 `scrape_all.py` 自动完成抓取，`parse_jora.py` 解析。

**搜索 URL**（从 `keywords.json` 动态生成）：
- 模板：`https://au.jora.com/j?q={keyword+plus}&l={location}&sort=date`
- 关键词 = 所有 directions 的 `common` + 各 direction 的 `platform.jora`

> `parse_jora.py` 读取所有 `jora_extracted_*.json`，执行：
> - 相对 URL 补全 → `https://au.jora.com/job/xxx`
> - time_raw → time：调用 `time_utils.py` 转换，超5天过滤
> - 补充 source："Jora"，intro：""
> - 按 (title, company) 去重，keyword 保留最 niche（最长）的
> 输出 `$WORK/tmp/jobs_jora.json`

### Step 3：Indeed

> 由 `scrape_all.py` 自动完成抓取，`parse_indeed.py` 解析。

**搜索 URL**（从 `keywords.json` 动态生成）：
- 模板：`https://au.indeed.com/jobs?q={keyword+plus}&l={location}&sort=date`
- 关键词 = 所有 directions 的 `common` + 各 direction 的 `platform.indeed`

> `parse_indeed.py` 读取所有 `indeed_extracted_*.json`，执行：
> - 从 url_jk 构建完整 URL → `https://au.indeed.com/viewjob?jk=<值>`
> - 补充 source："Indeed"，time：""，intro：""
> - 按 (title, company) 去重，keyword 保留最 niche（最长）的
> 输出 `$WORK/tmp/jobs_indeed.json`

### Step 4：LinkedIn

> 由 `scrape_all.py` 自动完成抓取（含 3 步 scroll），`parse_linkedin.py` 解析。
> LinkedIn 虚拟列表只渲染可见区域 ~7 条，`scrape_all.py` 自动执行 3 步 scrollIntoView + wait 触发懒加载（实测 7→12→18→22/25 条）。

**搜索 URL**（从 `keywords.json` 动态生成，每个取前 15 条，`sortBy=DD` = 按日期排序）：
- 模板：`https://www.linkedin.com/jobs/search/?keywords={keyword+plus}&location={location}&sortBy=DD`
- 关键词 = 所有 directions 的 `common` + 各 direction 的 `platform.linkedin`

> `parse_linkedin.py` 读取所有 `linkedin_extracted_*.json`，执行：
> - 从 url_id 构建完整 URL → `https://www.linkedin.com/jobs/view/<JOBID>/`
> - time_raw → time：调用 `time_utils.py` 转换，**time 为空则跳过**（不允许空字段），超5天过滤
> - 补充 source："LinkedIn"，intro：""
> - 按 (title, company) 去重，keyword 保留最 niche（最长）的
> 输出 `$WORK/tmp/jobs_linkedin.json`

---

## Step 5：合并 + 去重 + 对比 master

> ⚠️ **`is_new` 只在这一步赋值**。逻辑全在 `merge_jobs.py`，直接运行：

```bash
python3 "$SCRIPTS/merge_jobs.py" \
  --work-dir "$WORK" \
  --today "$TODAY"
```

脚本完成后输出 `tmp/job_data.json`，并打印各来源加载数、新职位数。
> 去重时 keyword 保留最 niche（最长）的：同一个职位被 "digital marketing" 和 "digital marketing specialist" 都搜到，保留后者。

**脚本运行后，主 Agent 继续**：用 Bash 读取 top5 摘要 → 为每条补写 `reason` → 用预置脚本回写。

```bash
# 1. 读取 top5 摘要（给 AI 看）
python3 -c "
import json
with open('$WORK/tmp/job_data.json') as f:
    d = json.load(f)
for j in d['top5']:
    print(j['rank'], j['title'], '|', j['company'], '|', j.get('cat'), '|', j.get('china'))
"
```

主 Agent 根据输出，参照 `profile.json` 的 `background` 和 `strengths` 字段，为每条匹配最相关的优势写一句中文理由，调用预置脚本写入：

```bash
# 2. 用 write_reasons.py 写入（AI 只需生成 JSON 数组，不写 Python 代码）
python3 "$SCRIPTS/write_reasons.py" \
  "$WORK/tmp/job_data.json" \
  '["理由1...","理由2...","理由3...","理由4...","理由5..."]'
```

> ⚠️ **禁止用 `python3 -c` 写入 reason**。必须用 `write_reasons.py`，AI 只需把5条理由放进 JSON 数组字符串传参。

---

## Step 6：生成 Excel

```bash
python3 "$SCRIPTS/generate_excel.py" \
  --data-file "$WORK/tmp/job_data.json" \
  --output "$WORK/daily/job-search-${TODAY}.xlsx" \
  --master "$WORK/job-search-master.xlsx" \
  --date "$TODAY"
```

---

## Step 7：清理 + 关闭 CDP Chrome

```bash
# 1. 清理 tmp 临时文件
python3 "$SCRIPTS/cleanup_tmp.py" --work-dir "$WORK"

# 2. 关闭 CDP Chrome（kill 占用 9222 端口的进程）
CDP_PID=$(lsof -ti :9222 2>/dev/null)
if [ -n "$CDP_PID" ]; then
  kill "$CDP_PID" 2>/dev/null
  echo "CDP Chrome (PID $CDP_PID) closed"
else
  echo "CDP Chrome already closed"
fi

# 3. 把 launch_chrome.sh 的 PROFILE 改回默认路径
sed -i '' 's|^PROFILE=.*|PROFILE="$HOME/Library/Application Support/Google/Chrome"|' "$SCRIPTS/launch_chrome.sh"
```
> 结束后必须把 PROFILE 改回默认路径，防止下次误用 debug profile。

---

## 参考信息

### 用户背景

> 由 `profile.json` 的 `background` 和 `strengths` 字段定义。默认 profile 见 `$WORK/profile.json`。

### 共用规则

#### 发布时间转换（以 NOW_SYDNEY 为基准）

**规则说明**：
- 小时级别（"Xh ago" / "just posted" / "today"）→ 精确到 `YYYY-MM-DD HH:MM`
- 天/周级别（"Xd ago" / "yesterday" / "Xw ago"）→ 只保留 `YYYY-MM-DD`
- 超过 5 天 → **跳过不收录**
- 无时间信息 → `""`

**时间解析已统一到预置脚本 `scripts/time_utils.py`**，提供：
- `parse_time(raw, now)` — 将原始时间字符串转为 Sydney 时间
- `within_max_days(time_str, now, max_days=5)` — 检查是否在指定天数以内（默认5天）
- `get_now_sydney()` — 获取当前悉尼时间
- CLI 模式：`python3 time_utils.py --convert /path/to/jobs.json` — 批量转换 `time_raw` → `time` 并过滤 >5天

#### is_new 字段
- **Step 1-4抓取时禁止设置**
- 只在 Step 5（合并去重）由主Agent与master对比后统一赋值

### 职位分类（cat 字段）

> 分类规则由 `profile.json` 的 `categories` 数组定义。支持三种匹配模式（按顺序优先级）：
> - `patterns`: 子字符串 any-of 匹配
> - `match_all`: 多组关键词 AND 逻辑（每组至少命中一个）
> - `patterns_regex`: 正则表达式
> - `default: true`: 兜底分类
>
> 每个分类关联一个 `direction`，用于分 sheet 和生成链接。

### preferred 字段

> 由 `profile.json` 的 `preferred_companies` 定义。字段名、图标、标签、关键词列表全部可配置。

### JSON 字段格式

```json
{
  "cat": "Digital Marketing",
  "title": "Digital Marketing Specialist",
  "company": "Bras N Things",
  "intro": "澳大利亚知名内衣零售品牌，200+门店",
  "china": false,
  "source": "SEEK",
  "loc": "Pyrmont, Sydney NSW",
  "time": "2026-03-06",
  "salary": "$90,000 - $100,000",
  "url": "https://www.seek.com.au/job/90759468"
}
```

### Top 5 推荐

Top5 由 `merge_jobs.py` 自动按 `profile.json` 的 `priority` 配置评分筛出，每家公司只取1个。

`reason` 字段留空，**由主 Agent 在 Step 5 脚本运行后逐条补写**，每条一句中文理由，参考 `profile.json` 的 `background` 字段。

Top5 数据格式：
```json
{
  "rank": 1,
  "title": "...", "company": "...", "cat": "...",
  "reason": "中国品牌⭐，双语要求完全匹配语言优势",
  "china": true, "source": "SEEK", "url": "...", "is_new": true
}
```

### 断点续传机制

每个 `--platform` 调用独立检查 `*_extracted_*.json` 文件数（而非 `jobs_*.json`），已抓完的平台自动跳过：
- `--platform seek` → 检查 `seek_extracted_*.json` 是否 ≥ URL 总数（`common` + `platform.seek` 的关键词数）
- `--platform jora` → 同上
- `--platform indeed` → 同上
- `--platform linkedin` → 同上
- **`--keyword` 模式**：跳过平台级检查，仅由每个 URL 的 per-URL checkpoint 控制

即使 Agent 因 context 压缩重启，重跑不会覆盖已成功的平台。某平台失败只需重跑该平台。

### 失败兜底

主Agent浏览器操作（Step 1-4）可能因超时、被拦截或其他原因失败。

**解析脚本运行后检查**：
```bash
# 检查输出文件是否存在且非空
[ -s "$WORK/tmp/jobs_xxx.json" ] && echo "OK" || echo "EMPTY"
```

- **输出存在且非空** → 继续下一步
- **输出不存在或为空** → 打印警告，**继续后续步骤**（不中断整个流程）
  - `merge_jobs.py` 已能处理某平台数据缺失（该平台计0条，不影响其他平台的合并）

### 已知限制

- **Chrome CDP 独立实例**：Step 0 把 `launch_chrome.sh` PROFILE 改为 `~/chrome-debug-profile` 再启动，Step 7 改回默认路径；可和日常 Chrome 并存
- SEEK / Jora 若 navigate 超时，该 URL 跳过，其他 URL 继续
- Indeed 列表页不显示发布时间，time 字段留空（已接受）
- Indeed 会周期性触发 Cloudflare 验证，导致抓取失败；遇到时需用户在 CDP Chrome 中手动打开 au.indeed.com 通过验证后重跑 `--platform indeed`
- LinkedIn 使用虚拟列表，初始仅渲染 ~7 条；`scrape_all.py` 自动 3 步 scroll 触发懒加载（18-22/25 条），LinkedIn tab 必须在前台
- SEEK / Jora / Indeed / LinkedIn 均依赖 Chrome 已有的登录 session，若 session 过期需用户手动重新登录
- LinkedIn 未登录时自动跳过并警告
- 总运行时间约 15-20 分钟（4 平台顺序执行，每个独立 CDP 连接，延迟 10-13s）
- `cleanup_tmp.py` 用白名单模式清除 tmp/ 下临时文件（含昨天残留），只删除匹配 `WHITELIST_PATTERNS` 的文件
- **Windows**：`launch_chrome.sh` 是 bash 脚本，需通过 Git Bash 或 WSL 运行；Chrome 路径和 profile 目录与 macOS 不同，AI 需根据 OS 自动适配
- **依赖**：Python 3.10+、pip、playwright（含 chromium）、openpyxl、pandas；环境检测在 Step 0 前置自动执行

### 故障排查

| 症状 | 原因 | 修复 |
|------|------|------|
| CDP 连接失败 / `connect ECONNREFUSED` | Chrome 没用 `--remote-debugging-port=9222` 启动 | 关闭所有 Chrome → `bash "$SCRIPTS/launch_chrome.sh"` |
| Indeed 全部 0 条 | Cloudflare 拦截（cookie 过期） | 用户在 CDP Chrome 手动访问 au.indeed.com 通过验证 → 重跑 `--platform indeed` |
| LinkedIn 只有 ~7 条 | tab 不在前台，IntersectionObserver 未触发 | 确保 LinkedIn tab 可见且为活跃窗口 → 重跑 `--platform linkedin` |
| LinkedIn 自动跳过 | 未登录 / session 过期 | 用户在 CDP Chrome 手动登录 LinkedIn → 重跑 |
| parse 输出空 JSON `[]` | extracted 文件为空或格式异常 | 检查 `$WORK/tmp/*_extracted_*.json` 内容，确认 JS 提取逻辑匹配当前页面结构 |
| merge 报 KeyError | 某平台 parse 脚本输出 schema 变了 | 检查对应 `parse_*.py` 的字段映射，确保输出包含 title/company/url/source |
| Excel 生成报错 | `profile.json` schema 不匹配 | 对照 `profile.template.json` 检查 categories/directions/preferred 结构 |
| navigate 超时 60s | 网络慢或平台限流 | 正常现象，自动跳过该 URL 继续下一个；频繁超时检查网络 |


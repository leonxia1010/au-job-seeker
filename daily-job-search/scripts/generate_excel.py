#!/usr/bin/env python3
"""
每日职位搜索 Excel 生成器（profile.json 驱动）
生成日报 + 更新 master 汇总文件
"""
import argparse, json, os, sys
from datetime import datetime
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from profile_utils import load_profile, get_cat_colors, get_preferred_field

# ═══════════════════════════════════════════
# 样式常量（与 profile 无关的纯视觉定义）
# ═══════════════════════════════════════════
FONT_NAME = 'Arial'
FONT_SIZE = 10
TITLE_SIZE = 14
SUBTITLE_SIZE = 10

HEADER_FILL = PatternFill(start_color='1F4E79', end_color='1F4E79', fill_type='solid')
HEADER_FONT = Font(name=FONT_NAME, bold=True, color='FFFFFF', size=11)
TITLE_FONT = Font(name=FONT_NAME, bold=True, size=TITLE_SIZE, color='1F4E79')
SUBTITLE_FONT = Font(name=FONT_NAME, size=9, color='666666')
LINK_FONT = Font(name=FONT_NAME, color='0563C1', size=FONT_SIZE)
NORMAL_FONT = Font(name=FONT_NAME, size=FONT_SIZE)
BOLD_FONT = Font(name=FONT_NAME, bold=True, size=FONT_SIZE)
SECTION_FONT = Font(name=FONT_NAME, bold=True, size=12, color='1F4E79')

TITLE_ROW_HEIGHT = 35
HEADER_ROW_HEIGHT = 28
DATA_ROW_HEIGHT = 40
CONFIG_TITLE_HEIGHT = 30

DATA_ALIGN = Alignment(vertical='center', wrap_text=True)
CENTER_ALIGN = Alignment(horizontal='center', vertical='center', wrap_text=True)
HEADER_ALIGN = Alignment(horizontal='center', vertical='center')

NEW_FILL = PatternFill(start_color='C6EFCE', end_color='C6EFCE', fill_type='solid')
NEW_FONT = Font(name=FONT_NAME, bold=True, color='006100', size=FONT_SIZE)
STAR_FILL = PatternFill(start_color='FFF2CC', end_color='FFF2CC', fill_type='solid')

THIN_BORDER = Border(
    left=Side(style='thin', color='D9D9D9'),
    right=Side(style='thin', color='D9D9D9'),
    top=Side(style='thin', color='D9D9D9'),
    bottom=Side(style='thin', color='D9D9D9')
)

SOURCE_FILLS = {
    'SEEK': 'E8F5E9',
    'LinkedIn': 'E3F2FD',
    'Indeed': 'FFF3E0',
    'Glassdoor': 'F3E5F5',
    'Jora': 'FCE4D6',
    'Adzuna': 'E8EAF6',
}

DAILY_WIDTHS = [5, 6, 20, 32, 26, 35, 8, 12, 18, 22, 10, 15, 14]
MASTER_WIDTHS = [12, 12, 20, 35, 28, 35, 8, 12, 18, 22, 15, 14, 12]
TOP5_WIDTHS = [6, 6, 35, 30, 20, 45, 8, 12, 14]

# ── 运行时由 profile 设置的全局变量 ──────────────────────────────────────────
CAT_FILLS = {}       # {cat_name: color_hex}
PREF_FIELD = 'preferred'
PREF_ICON = '⭐'
PREF_LABEL = '偏好公司'


# ═══════════════════════════════════════════
# 工具函数
# ═══════════════════════════════════════════
_fill_cache = {}
def get_fill(color_hex):
    if color_hex not in _fill_cache:
        _fill_cache[color_hex] = PatternFill(start_color=color_hex, end_color=color_hex, fill_type='solid')
    return _fill_cache[color_hex]

def write_header_row(ws, row, headers, widths=None):
    for c, h in enumerate(headers, 1):
        cell = ws.cell(row, c, h)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = HEADER_ALIGN
        cell.border = THIN_BORDER
    ws.row_dimensions[row].height = HEADER_ROW_HEIGHT
    if widths:
        for c, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(c)].width = w

def write_job_row(ws, row, idx, job):
    is_new = job.get('is_new', False)
    preferred = job.get(PREF_FIELD, False)
    cat = job.get('cat', '')
    source = job.get('source', '其他')
    values = [
        idx,
        '🆕' if is_new else '',
        cat,
        job.get('title', ''),
        job.get('company', ''),
        job.get('intro', ''),
        PREF_ICON if preferred else '',
        source,
        job.get('keyword', ''),
        job.get('loc', ''),
        job.get('time', ''),
        job.get('salary', ''),
        ''
    ]
    ws.row_dimensions[row].height = DATA_ROW_HEIGHT
    for c, val in enumerate(values, 1):
        cell = ws.cell(row, c, val)
        cell.border = THIN_BORDER
        cell.font = NORMAL_FONT
        cell.alignment = DATA_ALIGN
        if c == 1:
            cell.font = BOLD_FONT
            cell.alignment = CENTER_ALIGN
        if c in (2, 7, 8):
            cell.alignment = CENTER_ALIGN
        if c == 2 and is_new:
            cell.fill = NEW_FILL
            cell.font = NEW_FONT
            cell.alignment = CENTER_ALIGN
        if c == 3 and cat in CAT_FILLS:
            cell.fill = get_fill(CAT_FILLS[cat])
        if c == 7 and preferred:
            cell.fill = STAR_FILL
        if c == 8 and source in SOURCE_FILLS:
            cell.fill = get_fill(SOURCE_FILLS[source])
    url = job.get('url', '')
    if url:
        link_cell = ws.cell(row, 13, '点击申请 →')
        link_cell.hyperlink = url
        link_cell.font = LINK_FONT
        link_cell.border = THIN_BORDER
        link_cell.alignment = CENTER_ALIGN


# ═══════════════════════════════════════════
# Sheet 生成器
# ═══════════════════════════════════════════
def hide_gridlines(ws):
    ws.views.sheetView[0].showGridLines = False

def create_top5_sheet(ws, top5, date_str, profile):
    ws.title = 'Top 5 推荐'
    hide_gridlines(ws)
    ws.merge_cells('A1:I1')

    name = profile.get('name', '')
    title = profile.get('report_title', '每日职位搜索报告')
    ws['A1'] = f'🔍 {name} {title} — {date_str}'
    ws['A1'].font = TITLE_FONT
    ws['A1'].alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[1].height = TITLE_ROW_HEIGHT

    ws.merge_cells('A2:I2')
    directions = profile.get('directions', [])
    dir_labels = ' + '.join(d['label'] for d in directions)
    location = 'Sydney'  # will be overridden by caller if needed
    subtitle_tmpl = profile.get('subtitle', '{directions} · {location} + Remote · {preferred_icon}=有{preferred_label}业务 · 🆕=今日新增')
    subtitle = subtitle_tmpl.format(
        directions=dir_labels,
        location=location,
        preferred_icon=PREF_ICON,
        preferred_label=PREF_LABEL,
    )
    ws['A2'] = subtitle
    ws['A2'].font = SUBTITLE_FONT
    ws['A2'].alignment = Alignment(horizontal='center')

    pref_header = f'{PREF_LABEL}{PREF_ICON}'
    headers = ['排名', '🆕', '职位名称', '公司', '类别', '匹配理由', pref_header, '信息来源', '申请链接']
    write_header_row(ws, 4, headers, TOP5_WIDTHS)

    for i, job in enumerate(top5, 5):
        is_new = job.get('is_new', False)
        preferred = job.get(PREF_FIELD, False)
        ws.row_dimensions[i].height = DATA_ROW_HEIGHT
        vals = [job.get('rank', i-4), '🆕' if is_new else '', job.get('title',''),
                job.get('company',''), job.get('cat',''), job.get('reason',''),
                PREF_ICON if preferred else '', job.get('source',''), '']
        for c, val in enumerate(vals, 1):
            cell = ws.cell(i, c, val)
            cell.border = THIN_BORDER
            cell.font = NORMAL_FONT
            cell.alignment = DATA_ALIGN
            if c == 1:
                cell.font = BOLD_FONT
                cell.alignment = CENTER_ALIGN
            if c in (2, 7, 8):
                cell.alignment = CENTER_ALIGN
            if c == 2 and is_new:
                cell.fill = NEW_FILL
                cell.font = NEW_FONT
                cell.alignment = CENTER_ALIGN
            if c == 7 and preferred:
                cell.fill = STAR_FILL
        url = job.get('url', '')
        if url:
            lc = ws.cell(i, 9, '点击申请 →')
            lc.hyperlink = url
            lc.font = LINK_FONT
            lc.border = THIN_BORDER
            lc.alignment = CENTER_ALIGN

    ws.freeze_panes = 'A5'

def create_jobs_sheet(ws, title, jobs, widths=None):
    ws.title = title
    hide_gridlines(ws)
    pref_header = f'{PREF_LABEL}{PREF_ICON}'
    headers = ['#', '🆕', '类别', '职位名称', '公司', '公司介绍', pref_header,
               '信息来源', '搜索关键词', '地点', '发布时间', '薪资', '申请链接']
    write_header_row(ws, 1, headers, widths or DAILY_WIDTHS)
    for i, job in enumerate(jobs, 1):
        write_job_row(ws, i+1, i, job)
    ws.freeze_panes = 'A2'


# ═══════════════════════════════════════════
# 快捷链接 + 搜索配置（适配 directions 结构）
# ═══════════════════════════════════════════
_CITY_STATE = {
    'sydney': 'NSW', 'melbourne': 'VIC', 'brisbane': 'QLD', 'perth': 'WA',
    'adelaide': 'SA', 'canberra': 'ACT', 'hobart': 'TAS', 'darwin': 'NT',
    'gold coast': 'QLD', 'newcastle': 'NSW',
}

def _build_loc(location):
    loc = location.lower()
    state = _CITY_STATE.get(loc, 'NSW')
    city = loc.title().replace(' ', '+')
    return f"All-{city}-{state}", f"{city}+{state}"

def _flatten_keywords(keywords_config):
    """从 keywords.json 按 direction 提取关键词。兼容新旧结构。
    返回 [(direction_label, [keywords])] 列表。"""
    if 'directions' in keywords_config:
        groups = []
        for did, dir_cfg in keywords_config['directions'].items():
            kws = list(dir_cfg.get('common', []))
            for plat_kws in dir_cfg.get('platform', {}).values():
                for kw in plat_kws:
                    if kw not in kws:
                        kws.append(kw)
            label = did.title()
            groups.append((did, label, kws))
        return groups
    else:
        # 旧结构兼容：用简单启发式分 marketing/developer
        dev_patterns = ['developer', 'engineer', 'software', 'full stack', 'full-stack']
        all_kws = list(keywords_config.get('common', []))
        for plat_kws in keywords_config.get('platform', {}).values():
            for kw in plat_kws:
                if kw not in all_kws:
                    all_kws.append(kw)
        mkt = [kw for kw in all_kws if not any(p in kw.lower() for p in dev_patterns)]
        dev = [kw for kw in all_kws if any(p in kw.lower() for p in dev_patterns)]
        groups = []
        if mkt:
            groups.append(('marketing', 'Marketing', mkt))
        if dev:
            groups.append(('developer', 'Developer', dev))
        return groups

def create_links_sheet(ws, keywords_config=None, profile=None):
    ws.title = '快捷搜索链接'
    hide_gridlines(ws)
    ws.merge_cells('A1:E1')
    ws['A1'] = '📌 每日快捷搜索链接'
    ws['A1'].font = TITLE_FONT
    ws['A1'].alignment = Alignment(vertical='center')
    ws.row_dimensions[1].height = TITLE_ROW_HEIGHT

    if not keywords_config:
        ws.column_dimensions['A'].width = 40
        ws.cell(3, 1, '未找到 keywords.json 配置').font = NORMAL_FONT
        return

    ws.column_dimensions['A'].width = 30
    ws.column_dimensions['B'].width = 10
    ws.column_dimensions['C'].width = 12
    ws.column_dimensions['D'].width = 10
    ws.column_dimensions['E'].width = 10

    location = keywords_config.get('location', 'sydney').lower()
    seek_loc, default_loc = _build_loc(location)

    def gen_urls(kw):
        kw_slug = kw.replace(' ', '-')
        kw_plus = kw.replace(' ', '+')
        return [
            f"https://www.seek.com.au/{kw_slug}-jobs/in-{seek_loc}?sortmode=ListedDate",
            f"https://www.linkedin.com/jobs/search/?keywords={kw_plus}&location={default_loc}&sortBy=DD",
            f"https://au.indeed.com/jobs?q={kw_plus}&l={default_loc}&sort=date",
            f"https://au.jora.com/j?q={kw_plus}&l={default_loc}&sort=date",
        ]

    def write_group(ws, start_row, label, icon, keywords):
        ws.merge_cells(start_row=start_row, start_column=1, end_row=start_row, end_column=5)
        cell = ws.cell(start_row, 1, f'{icon} {label}')
        cell.font = SECTION_FONT
        cell.alignment = Alignment(vertical='center')
        ws.row_dimensions[start_row].height = CONFIG_TITLE_HEIGHT
        headers = ['关键词', 'SEEK', 'LinkedIn', 'Indeed', 'Jora']
        write_header_row(ws, start_row + 1, headers)
        r = start_row + 2
        for kw in keywords:
            ws.row_dimensions[r].height = DATA_ROW_HEIGHT
            kw_cell = ws.cell(r, 1, kw)
            kw_cell.border = THIN_BORDER
            kw_cell.font = NORMAL_FONT
            kw_cell.alignment = DATA_ALIGN
            for c, url in enumerate(gen_urls(kw), 2):
                lc = ws.cell(r, c, '打开 →')
                lc.hyperlink = url
                lc.font = LINK_FONT
                lc.border = THIN_BORDER
                lc.alignment = CENTER_ALIGN
            r += 1
        return r

    # 按 direction 分组写链接，icon 从 profile 取
    dir_icons = {}
    if profile:
        for d in profile.get('directions', []):
            dir_icons[d['id']] = d.get('icon', '')

    groups = _flatten_keywords(keywords_config)
    next_row = 3
    for did, label, kws in groups:
        icon = dir_icons.get(did, '')
        next_row = write_group(ws, next_row, label, icon, kws) + 1


# ═══════════════════════════════════════════
# Master 文件（动态 direction）
# ═══════════════════════════════════════════
def update_master(master_path, job_groups, directions, date_str):
    """
    job_groups: {direction_id: [jobs]}
    directions: profile['directions'] 列表
    """
    import pandas as pd

    pref_header = f'{PREF_LABEL}{PREF_ICON}'

    def jobs_to_records(jobs):
        return [{
            '首次出现': date_str, '最近出现': date_str,
            '类别': j['cat'], '职位名称': j['title'], '公司': j['company'],
            '公司介绍': j.get('intro', ''), pref_header: PREF_ICON if j.get(PREF_FIELD) else '',
            '信息来源': j.get('source', ''), '搜索关键词': j.get('keyword', ''),
            '地点': j.get('loc', ''), '薪资': j.get('salary', ''), '申请链接': j.get('url', ''),
        } for j in jobs]

    def merge_df(existing, new_records):
        df_new = pd.DataFrame(new_records)
        if existing.empty:
            return df_new
        if df_new.empty:
            return existing
        combined = pd.concat([existing, df_new], ignore_index=True)
        combined['_key'] = combined['职位名称'].str.strip().str.lower() + '|' + combined['公司'].str.strip().str.lower()
        combined = combined.sort_values('首次出现')
        combined = combined.drop_duplicates(subset='_key', keep='first')
        new_keys = set(df_new['职位名称'].str.strip().str.lower() + '|' + df_new['公司'].str.strip().str.lower())
        combined.loc[combined['_key'].isin(new_keys), '最近出现'] = date_str
        combined = combined.drop(columns='_key')
        combined = combined.sort_values('首次出现', ascending=False)
        return combined

    # 按 direction 读取现有 master sheets
    existing_dfs = {}
    if os.path.exists(master_path):
        for d in directions:
            try:
                existing_dfs[d['id']] = pd.read_excel(master_path, sheet_name=d['master_sheet'])
            except Exception:
                existing_dfs[d['id']] = pd.DataFrame()
    else:
        for d in directions:
            existing_dfs[d['id']] = pd.DataFrame()

    merged_dfs = {}
    for d in directions:
        did = d['id']
        new_records = jobs_to_records(job_groups.get(did, []))
        merged_dfs[did] = merge_df(existing_dfs.get(did, pd.DataFrame()), new_records)

    master_headers = ['首次出现', '最近出现', '类别', '职位名称', '公司', '公司介绍',
                      pref_header, '信息来源', '搜索关键词', '地点', '薪资', '申请链接']

    wb = openpyxl.Workbook()
    first = True
    for d in directions:
        did = d['id']
        df = merged_dfs[did]
        if first:
            ws = wb.active
            first = False
        else:
            ws = wb.create_sheet()
        ws.title = d['master_sheet']
        hide_gridlines(ws)
        write_header_row(ws, 1, master_headers, MASTER_WIDTHS)
        for i, (_, row) in enumerate(df.iterrows(), 2):
            ws.row_dimensions[i].height = DATA_ROW_HEIGHT
            for c, col in enumerate(master_headers, 1):
                val = row.get(col, '')
                if pd.isna(val):
                    val = ''
                cell = ws.cell(i, c, val)
                cell.border = THIN_BORDER
                cell.font = NORMAL_FONT
                cell.alignment = DATA_ALIGN
                if c in (1, 2):
                    cell.alignment = CENTER_ALIGN
                if c == 3 and str(val) in CAT_FILLS:
                    cell.fill = get_fill(CAT_FILLS[str(val)])
                if c == 7 and val == PREF_ICON:
                    cell.fill = STAR_FILL
                    cell.alignment = CENTER_ALIGN
                if c == 8 and str(val) in SOURCE_FILLS:
                    cell.fill = get_fill(SOURCE_FILLS[str(val)])
                    cell.alignment = CENTER_ALIGN
            url = row.get('申请链接', '')
            if url and not pd.isna(url):
                lc = ws.cell(i, 12, '点击申请 →')
                lc.hyperlink = str(url)
                lc.font = LINK_FONT
                lc.border = THIN_BORDER
                lc.alignment = CENTER_ALIGN
        ws.freeze_panes = 'A2'

    # 统计摘要 sheet
    ws_stats = wb.create_sheet('统计摘要')
    hide_gridlines(ws_stats)
    ws_stats.merge_cells('A1:B1')
    ws_stats['A1'] = '📊 职位搜索统计摘要'
    ws_stats['A1'].font = TITLE_FONT
    ws_stats['A1'].alignment = Alignment(vertical='center')
    ws_stats.row_dimensions[1].height = TITLE_ROW_HEIGHT

    stats = [('最后更新', date_str)]
    total = 0
    for d in directions:
        n = len(merged_dfs[d['id']])
        stats.append((f"{d['label']}总数", n))
        total += n
    stats.append(('总计', total))
    stats.append(('', ''))
    for d in directions:
        new_count = sum(1 for j in job_groups.get(d['id'], []) if j.get('is_new'))
        stats.append((f"今日新增{d['label']}", new_count))
    stats.append(('', ''))
    pref_total = 0
    for d in directions:
        df = merged_dfs[d['id']]
        if not df.empty and pref_header in df.columns:
            pref_total += len(df[df[pref_header] == PREF_ICON])
    stats.append((f'有{PREF_LABEL}业务', pref_total))

    for i, (k, v) in enumerate(stats, 3):
        ck = ws_stats.cell(i, 1, k)
        cv = ws_stats.cell(i, 2, v)
        ck.font = BOLD_FONT
        cv.font = NORMAL_FONT
        ck.alignment = DATA_ALIGN
        cv.alignment = CENTER_ALIGN
        ck.border = THIN_BORDER
        cv.border = THIN_BORDER
        ws_stats.row_dimensions[i].height = 22
    ws_stats.column_dimensions['A'].width = 20
    ws_stats.column_dimensions['B'].width = 15

    wb.save(master_path)
    return {d['id']: len(merged_dfs[d['id']]) for d in directions}


# ═══════════════════════════════════════════
# 主程序
# ═══════════════════════════════════════════
def main():
    global CAT_FILLS, PREF_FIELD, PREF_ICON, PREF_LABEL

    parser = argparse.ArgumentParser(description='Generate job search Excel reports')
    parser.add_argument('--data', help='JSON string of job data')
    parser.add_argument('--data-file', help='Path to JSON file with job data')
    parser.add_argument('--output', required=True, help='Output path for daily report')
    parser.add_argument('--master', required=True, help='Path to master file')
    parser.add_argument('--date', default=datetime.now().strftime('%Y-%m-%d'), help='Date string YYYY-MM-DD')
    args = parser.parse_args()

    # ── 加载数据 ─────────────────────────────────────────────────────────────
    if args.data_file:
        with open(args.data_file, 'r') as f:
            data = json.load(f)
    elif args.data:
        data = json.loads(args.data)
    else:
        print("Error: provide --data or --data-file", file=sys.stderr)
        sys.exit(1)

    # ── 加载 profile + keywords ──────────────────────────────────────────────
    profile_path = None
    keywords_config = None
    if args.data_file:
        base_dir = os.path.dirname(os.path.dirname(args.data_file))
        profile_path = os.path.join(base_dir, 'profile.json')
        kw_path = os.path.join(base_dir, 'keywords.json')
        if os.path.exists(kw_path):
            with open(kw_path, encoding='utf-8') as f:
                keywords_config = json.load(f)

    profile = load_profile(profile_path)

    # 设置 profile 驱动的全局变量
    CAT_FILLS = get_cat_colors(profile.get('categories', []))
    PREF_FIELD, PREF_ICON, PREF_LABEL = get_preferred_field(profile)
    directions = profile.get('directions', [])

    # ── 按 direction 提取数据 ────────────────────────────────────────────────
    top5 = data.get('top5', [])
    job_groups_all = {}  # direction_id -> all jobs
    job_groups_new = {}  # direction_id -> new jobs only (for daily report)
    for d in directions:
        did = d['id']
        all_jobs = data.get(did, [])
        job_groups_all[did] = all_jobs
        job_groups_new[did] = [j for j in all_jobs if j.get('is_new')]

    # ── 输出路径冲突处理 ─────────────────────────────────────────────────────
    output = args.output
    if os.path.exists(output):
        base, ext = os.path.splitext(output)
        n = 2
        while os.path.exists(f"{base}-{n}{ext}"):
            n += 1
        output = f"{base}-{n}{ext}"
        print(f"File exists, saving as: {output}")

    # ── 生成日报 ─────────────────────────────────────────────────────────────
    wb = openpyxl.Workbook()
    create_top5_sheet(wb.active, top5, args.date, profile)
    for d in directions:
        create_jobs_sheet(wb.create_sheet(), d['label'], job_groups_new[d['id']])
    create_links_sheet(wb.create_sheet(), keywords_config, profile)
    wb.save(output)

    print(f"Daily report saved: {output}")
    for d in directions:
        print(f"  {d['label']}: {len(job_groups_new[d['id']])} new jobs")

    # ── 更新 master（用全量数据）──────────────────────────────────────────────
    totals = update_master(args.master, job_groups_all, directions, args.date)
    print(f"Master updated: {args.master}")
    for d in directions:
        print(f"  Total {d['label']}: {totals.get(d['id'], 0)}")


if __name__ == '__main__':
    main()

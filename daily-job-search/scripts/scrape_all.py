#!/usr/bin/env python3
"""
scrape_all.py — Playwright + CDP 单平台抓取

通过 CDP 连接用户已打开的 Chrome，每次只抓一个平台。
Agent 分别调用 4 次（每个平台独立进程），互不影响。
Indeed 崩了不影响 SEEK；某平台失败只需重跑该平台。

用法：
  python3 scrape_all.py --work-dir /path/to/work --platform seek
  python3 scrape_all.py --work-dir /path/to/work --platform seek --keyword "digital marketing"
  python3 scrape_all.py --work-dir /path/to/work --platform indeed

前置条件：
  Chrome 已启动并开启 CDP 调试端口（用 launch_chrome.sh 启动）
"""

import asyncio
import json
import os
import sys
import argparse
import random
import glob as glb
from urllib.parse import urlparse, parse_qs
from playwright.async_api import async_playwright


# ── 关键词 → URL 生成 ─────────────────────────────────────────────────────────

LOCATIONS = {
    'sydney':    {'seek': 'All-Sydney-NSW',       'default': 'Sydney+NSW'},
    'melbourne': {'seek': 'All-Melbourne-VIC',    'default': 'Melbourne+VIC'},
    'brisbane':  {'seek': 'All-Brisbane-QLD',     'default': 'Brisbane+QLD'},
    'perth':     {'seek': 'All-Perth-WA',         'default': 'Perth+WA'},
    'adelaide':  {'seek': 'All-Adelaide-SA',      'default': 'Adelaide+SA'},
    'canberra':  {'seek': 'All-Canberra-ACT',     'default': 'Canberra+ACT'},
    'hobart':    {'seek': 'All-Hobart-TAS',       'default': 'Hobart+TAS'},
    'darwin':    {'seek': 'All-Darwin-NT',         'default': 'Darwin+NT'},
    'gold coast':{'seek': 'All-Gold+Coast-QLD',   'default': 'Gold+Coast+QLD'},
    'newcastle': {'seek': 'All-Newcastle-NSW',    'default': 'Newcastle+NSW'},
}

def load_config(work_dir, platform):
    """从 keywords.json 加载配置：关键词 + 地点（兼容新旧结构）"""
    kw_path = os.path.join(work_dir, 'keywords.json')
    with open(kw_path, 'r', encoding='utf-8') as f:
        cfg = json.load(f)
    if 'directions' in cfg:
        # 新结构：按 direction 分组，flatten 所有 directions
        keywords = []
        for dir_cfg in cfg['directions'].values():
            keywords += dir_cfg.get('common', [])
            keywords += dir_cfg.get('platform', {}).get(platform, [])
    else:
        # 旧结构兼容
        keywords = cfg.get('common', []) + cfg.get('platform', {}).get(platform, [])
    location = cfg.get('location', 'sydney').lower()
    return keywords, location

def build_urls(keywords, platform, location):
    """根据关键词、平台、地点生成搜索 URL"""
    loc = LOCATIONS.get(location)
    if not loc:
        print(f"[WARN] Unknown location '{location}', falling back to sydney")
        loc = LOCATIONS['sydney']
    seek_loc = loc['seek']
    default_loc = loc['default']
    urls = []
    for kw in keywords:
        kw_plus = kw.replace(' ', '+')
        kw_slug = kw.replace(' ', '-')
        if platform == 'seek':
            urls.append(f"https://www.seek.com.au/{kw_slug}-jobs/in-{seek_loc}?sortmode=ListedDate")
        elif platform == 'jora':
            urls.append(f"https://au.jora.com/j?q={kw_plus}&l={default_loc}&sort=date")
        elif platform == 'indeed':
            urls.append(f"https://au.indeed.com/jobs?q={kw_plus}&l={default_loc}&sort=date")
        elif platform == 'linkedin':
            urls.append(f"https://www.linkedin.com/jobs/search/?keywords={kw_plus}&location={default_loc}&sortBy=DD")
    return urls


# ── JS 提取代码（从 SKILL.md 搬入，与 Chrome MCP javascript_tool 完全一致）────

JS_SEEK = """(() => {
  const pathMatch = window.location.pathname.match(/\\/([^/]+)-jobs\\//);
  const keyword = pathMatch ? pathMatch[1].replace(/-/g, ' ') : '';
  const jobs = [];
  const cards = document.querySelectorAll('article[data-testid]');
  cards.forEach((card, i) => {
    if (i >= 15) return;
    const titleEl = card.querySelector('a[data-automation="jobTitle"]') || card.querySelector('h3 a') || card.querySelector('a');
    const title = titleEl?.textContent?.trim() || '';
    const href = titleEl?.getAttribute('href') || '';
    const jobMatch = href.match(/\\/job\\/(\\d+)/);
    const url = jobMatch ? 'https://www.seek.com.au/job/' + jobMatch[1] : '';
    const company = (card.querySelector('a[data-automation="jobCompany"]') || card.querySelector('[data-automation="jobCompany"]'))?.textContent?.trim() || '';
    const loc = (card.querySelector('a[data-automation="jobLocation"]') || card.querySelector('[data-automation="jobLocation"]'))?.textContent?.trim() || '';
    const salary = card.querySelector('[data-automation="jobSalary"]')?.textContent?.trim() || '';
    const time_raw = (card.querySelector('[data-automation="jobListingDate"]') || card.querySelector('time'))?.textContent?.trim() || '';
    if (title && url) jobs.push({title, company, loc, salary, time_raw, url, keyword});
  });
  return JSON.stringify({count: jobs.length, jobs});
})()"""

JS_JORA = """(() => {
  const keyword = new URLSearchParams(window.location.search).get('q') || '';
  const jobs = [];
  const cards = document.querySelectorAll('.result');
  cards.forEach((card, i) => {
    if (i >= 15) return;
    const titleEl = card.querySelector('a.job-link.-desktop-only') || card.querySelector('a.job-link');
    const title = titleEl?.textContent?.trim() || '';
    let href = (titleEl?.getAttribute('href') || '').split('?')[0];
    const url = href.startsWith('/') ? 'https://au.jora.com' + href : href;
    const company = card.querySelector('.job-company')?.textContent?.trim() || '';
    const loc = card.querySelector('.job-location')?.textContent?.trim() || '';
    const salaryEl = card.querySelector('.job-salary, .salary');
    const salary = salaryEl?.textContent?.trim() || '';
    const timeEl = card.querySelector('.listing-date, .job-listed-date, time');
    let time_raw = timeEl?.textContent?.trim() || '';
    if (!time_raw) {
      const m = card.textContent.match(/(\\d+[hdwm]\\s*ago|just\\s*posted|today|yesterday|\\d+\\s*(?:hour|day|week|minute)s?\\s*ago)/i);
      time_raw = m ? m[0] : '';
    }
    if (title) jobs.push({title, company, loc, salary, time_raw, url, keyword});
  });
  return JSON.stringify({count: jobs.length, jobs});
})()"""

JS_INDEED = """(() => {
  const keyword = new URLSearchParams(window.location.search).get('q') || '';
  const jobs = [];
  const cards = document.querySelectorAll('.cardOutline');
  cards.forEach((card, i) => {
    if (i >= 15) return;
    const titleEl = card.querySelector('.jcs-JobTitle span, h2 span, a[data-jk] span');
    const title = titleEl?.textContent?.trim()?.replace(/\\s*-\\s*job post$/i, '') || '';
    const jkEl = card.querySelector('a[data-jk]');
    const url_jk = jkEl?.getAttribute('data-jk') || '';
    const companyEl = card.querySelector('[data-testid="company-name"], .companyName');
    const company = companyEl?.textContent?.trim() || '';
    const locEl = card.querySelector('[data-testid="text-location"], .companyLocation');
    const loc = locEl?.textContent?.trim() || '';
    let salary = '';
    const salMatch = card.textContent.match(/\\$[\\d,]+(?:\\s*[-\\u2013]\\s*\\$[\\d,]+)?(?:\\s*a\\s*(?:year|hour))?/i);
    if (salMatch) salary = salMatch[0];
    if (title && url_jk) jobs.push({title, company, loc, salary, url_jk, keyword});
  });
  return JSON.stringify({count: jobs.length, jobs});
})()"""

JS_LI_SCROLL_1 = """(() => {
  const container = document.querySelector('.jobs-search-results-list')
    || document.querySelector('.scaffold-layout__list');
  const items = container?.querySelectorAll('li.ember-view') || [];
  const total = items.length;
  const target = items[Math.min(9, total-1)];
  if (target) target.scrollIntoView({behavior: 'instant', block: 'center'});
  let withContent = 0;
  items.forEach(item => { if (item.querySelector('a[href*="/jobs/view/"]')) withContent++; });
  return JSON.stringify({step: 1, totalItems: total, withContent});
})()"""

JS_LI_SCROLL_2 = """(() => {
  const container = document.querySelector('.jobs-search-results-list')
    || document.querySelector('.scaffold-layout__list');
  const items = container?.querySelectorAll('li.ember-view') || [];
  const total = items.length;
  const target = items[Math.min(17, total-1)];
  if (target) target.scrollIntoView({behavior: 'instant', block: 'center'});
  let withContent = 0;
  items.forEach(item => { if (item.querySelector('a[href*="/jobs/view/"]')) withContent++; });
  return JSON.stringify({step: 2, totalItems: total, withContent});
})()"""

JS_LI_SCROLL_3 = """(() => {
  const container = document.querySelector('.jobs-search-results-list')
    || document.querySelector('.scaffold-layout__list');
  const items = container?.querySelectorAll('li.ember-view') || [];
  const total = items.length;
  const target = items[total-1];
  if (target) target.scrollIntoView({behavior: 'instant', block: 'center'});
  let withContent = 0;
  items.forEach(item => { if (item.querySelector('a[href*="/jobs/view/"]')) withContent++; });
  return JSON.stringify({step: 3, totalItems: total, withContent});
})()"""

JS_LI_EXTRACT = """(() => {
  const container = document.querySelector('.jobs-search-results-list')
    || document.querySelector('.scaffold-layout__list');
  const items = container?.querySelectorAll('li.ember-view') || [];
  const keyword = new URLSearchParams(window.location.search).get('keywords') || '';
  const activeMatch = window.location.href.match(/currentJobId=(\\d+)/);
  const activeJobId = activeMatch ? activeMatch[1] : '';
  let detailTime = '';
  document.querySelectorAll('.jobs-search__job-details span, .jobs-details span, .job-details-jobs-unified-top-card span').forEach(s => {
    if (!detailTime) {
      const m = s.textContent.trim().match(/^(\\d+\\s*(?:minute|hour|day|week|month)s?\\s*ago)$/i);
      if (m) detailTime = m[1];
    }
  });
  const jobs = [];
  items.forEach((item, i) => {
    if (i >= 15) return;
    const linkEl = item.querySelector('a[href*="/jobs/view/"]');
    if (!linkEl) return;
    const href = linkEl.getAttribute('href') || '';
    const idMatch = href.match(/\\/jobs\\/view\\/(\\d+)/);
    const url_id = idMatch ? idMatch[1] : '';
    if (!url_id) return;
    let title = '';
    const strongEl = linkEl.querySelector('strong');
    title = strongEl ? strongEl.textContent.trim() : linkEl.textContent.trim();
    const lines = title.split(/\\n/).map(s => s.trim()).filter(Boolean);
    if (lines.length >= 2 && lines[0] === lines[1]) title = lines[0];
    else if (lines.length >= 2) title = lines.reduce((a, b) => a.length <= b.length ? a : b);
    title = title.replace(/\\s*with verification$/i, '');
    const company = (item.querySelector('.artdeco-entity-lockup__subtitle span, .job-card-container__primary-description'))?.textContent?.trim() || '';
    const loc = (item.querySelector('.artdeco-entity-lockup__caption span, .job-card-container__metadata-wrapper li'))?.textContent?.trim() || '';
    const timeEl = item.querySelector('time');
    let time_raw = timeEl ? timeEl.textContent.trim().split('\\n')[0].trim() : '';
    if (!time_raw) {
      const m = item.textContent.match(/(\\d+\\s*(?:minute|hour|day|week|month)s?\\s*ago)/i);
      time_raw = m ? m[0] : '';
    }
    if (!time_raw && url_id === activeJobId && detailTime) {
      time_raw = detailTime;
    }
    const salMatch = item.textContent.match(/A?\\$[\\d,]+(?:\\.\\d+)?\\s*(?:[-\\u2013\\/]\\s*A?\\$[\\d,]+(?:\\.\\d+)?)?/);
    const salary = salMatch ? salMatch[0] : '';
    jobs.push({title, company, loc, time_raw, salary, url_id, keyword});
  });
  return JSON.stringify({count: jobs.length, jobs});
})()"""


# ── 关键词过滤 ────────────────────────────────────────────────────────────────

def filter_urls_by_keyword(urls, keyword):
    """Filter URLs to only those matching the keyword. Returns [(original_1based_index, url)]."""
    kw = keyword.lower().strip()
    kw_dash = kw.replace(' ', '-')
    kw_plus = kw.replace(' ', '+')
    results = []
    for i, url in enumerate(urls, 1):
        u = url.lower()
        if kw_dash in u or kw_plus in u:
            results.append((i, url))
    return results


# ── Cloudflare 检测与等待 ──────────────────────────────────────────────────────

async def detect_cloudflare(page):
    """检测当前页面是否是 Cloudflare challenge。"""
    title = await page.title()
    return 'just a moment' in title.lower()


async def wait_for_cloudflare(page, max_wait=30000):
    """等待 Cloudflare challenge 自动通过（real Chrome 指纹通常能自动过）。"""
    elapsed = 0
    interval = 3000
    while elapsed < max_wait:
        if not await detect_cloudflare(page):
            return True
        print(f"    [cloudflare] waiting... ({elapsed/1000:.0f}s)")
        await page.wait_for_timeout(interval)
        elapsed += interval
    print(f"    [cloudflare] timeout after {max_wait/1000:.0f}s")
    return False


# ── Indeed 专用：模拟人类搜索 ──────────────────────────────────────────────────

async def human_search_indeed(page, keyword, location="Sydney NSW"):
    """模拟人类在 Indeed 搜索：导航到首页 → 输入关键词 → 点搜索。"""
    await page.goto('https://au.indeed.com', timeout=60000)
    await page.wait_for_timeout(2000 + random.randint(0, 1000))

    if await detect_cloudflare(page):
        await wait_for_cloudflare(page)

    # 清空并输入关键词（带打字延迟模拟人类）
    what_input = page.locator('input#text-input-what')
    await what_input.click()
    await what_input.fill('')
    await what_input.type(keyword, delay=random.randint(30, 80))

    await page.wait_for_timeout(500 + random.randint(0, 500))

    # 清空并输入地点
    where_input = page.locator('input#text-input-where')
    await where_input.click()
    await where_input.fill('')
    await where_input.type(location, delay=random.randint(30, 80))

    await page.wait_for_timeout(500 + random.randint(0, 500))

    # 点击搜索按钮
    await page.locator('button[type="submit"]').first.click()
    await page.wait_for_timeout(3000 + random.randint(0, 2000))

    if await detect_cloudflare(page):
        await wait_for_cloudflare(page)


async def human_browse_results(page):
    """搜索结果出来后，模拟人类浏览行为。"""
    # 1. 点击 "Date posted" 排序（Indeed 默认按相关性）
    try:
        date_btn = page.locator('button:has-text("Date posted"), a:has-text("Date posted"), button#filter-dateposted')
        if await date_btn.count() > 0:
            await date_btn.first.click()
            await page.wait_for_timeout(2000 + random.randint(0, 1000))
            # 如果弹出选项菜单，点 "Last 7 days" 或类似选项
            last_days = page.locator('a:has-text("Last 7 days"), li:has-text("Last 7 days")')
            if await last_days.count() > 0:
                await last_days.first.click()
                await page.wait_for_timeout(2000 + random.randint(0, 1000))
    except Exception:
        pass  # 排序按钮找不到不影响主流程

    # 2. 随机滚动页面（像在浏览结果）
    for _ in range(random.randint(2, 4)):
        scroll_y = random.randint(200, 600)
        await page.evaluate(f'window.scrollBy(0, {scroll_y})')
        await page.wait_for_timeout(800 + random.randint(0, 1200))

    # 3. 50% 概率随机点一个职位卡片看详情，再返回
    if random.random() < 0.5:
        try:
            cards = page.locator('.cardOutline')
            count = await cards.count()
            if count > 2:
                idx = random.randint(0, min(count - 1, 5))
                title_link = cards.nth(idx).locator('.jcs-JobTitle, h2 a, a[data-jk]').first
                if await title_link.count() > 0:
                    await title_link.click()
                    await page.wait_for_timeout(3000 + random.randint(0, 2000))
                    await page.go_back()
                    await page.wait_for_timeout(2000 + random.randint(0, 1000))
        except Exception:
            pass  # 点击失败不影响主流程

    # 4. 滚回顶部（准备提取）
    await page.evaluate('window.scrollTo(0, 0)')
    await page.wait_for_timeout(1000 + random.randint(0, 500))


async def scrape_indeed(page, indexed_urls, js_code, tmp_dir):
    """Indeed 专用：模拟人类搜索 → 浏览 → 提取。"""
    keyword_url_pairs = []
    for i, url in indexed_urls:
        q = parse_qs(urlparse(url).query).get('q', [''])[0].replace('+', ' ')
        keyword_url_pairs.append((i, q, url))

    for idx, (i, keyword, url) in enumerate(keyword_url_pairs):
        out_path = os.path.join(tmp_dir, f'indeed_extracted_{i}.json')
        # Per-URL checkpoint: skip if already scraped
        if os.path.exists(out_path) and os.path.getsize(out_path) > 2:
            with open(out_path) as f:
                cached = json.load(f)
            if cached:
                print(f"  [indeed][{i}] '{keyword}' → skip ({len(cached)} jobs cached)")
                continue
        try:
            # 人类搜索行为
            await human_search_indeed(page, keyword)
            # 人类浏览行为（滚动、点职位、排序）
            await human_browse_results(page)
            # 提取数据
            await page.wait_for_timeout(2000 + random.randint(0, 1000))
            result_str = await page.evaluate(js_code)
            data = json.loads(result_str)
            jobs = data.get('jobs', [])
        except Exception as e:
            print(f"  [indeed][{i}] failed: {type(e).__name__}: {e}")
            jobs = []

        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(jobs, f, ensure_ascii=False, indent=2)
        print(f"  [indeed][{i}] '{keyword}' → {len(jobs)} jobs")

        # 搜索间随机等待
        if idx < len(keyword_url_pairs) - 1:
            try:
                await page.wait_for_timeout(3000 + random.randint(0, 2000))
            except Exception:
                pass  # page 可能被 Cloudflare 重定向销毁


# ── 抓取逻辑 ────────────────────────────────────────────────────────────────

async def scrape_simple(page, platform, indexed_urls, js_code, tmp_dir):
    """Scrape SEEK/Jora: navigate + wait + extract, sequential per URL."""
    for i, url in indexed_urls:
        out_path = os.path.join(tmp_dir, f'{platform}_extracted_{i}.json')
        # Per-URL checkpoint: skip if already scraped
        if os.path.exists(out_path) and os.path.getsize(out_path) > 2:
            with open(out_path) as f:
                cached = json.load(f)
            if cached:
                print(f"  [{platform}][{i}] skip ({len(cached)} jobs cached)")
                continue
        try:
            await page.goto(url, timeout=60000)
            await page.wait_for_timeout(10000 + random.randint(0, 3000))

            if await detect_cloudflare(page):
                passed = await wait_for_cloudflare(page)
                if not passed:
                    print(f"  [{platform}][{i}] cloudflare blocked, skipping")
                    jobs = []
                    with open(out_path, 'w', encoding='utf-8') as f:
                        json.dump(jobs, f, ensure_ascii=False, indent=2)
                    print(f"  [{platform}][{i}] {len(jobs)} jobs -> {os.path.basename(out_path)}")
                    continue

            result_str = await page.evaluate(js_code)
            data = json.loads(result_str)
            jobs = data.get('jobs', [])
        except Exception as e:
            print(f"  [{platform}][{i}] failed: {type(e).__name__}: {e}")
            jobs = []

        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(jobs, f, ensure_ascii=False, indent=2)

        print(f"  [{platform}][{i}] {len(jobs)} jobs -> {os.path.basename(out_path)}")


async def scrape_linkedin(page, indexed_urls, tmp_dir):
    """Scrape LinkedIn: navigate + 3-step scroll + extract."""
    await page.bring_to_front()

    for i, url in indexed_urls:
        out_path = os.path.join(tmp_dir, f'linkedin_extracted_{i}.json')
        # Per-URL checkpoint: skip if already scraped
        if os.path.exists(out_path) and os.path.getsize(out_path) > 2:
            with open(out_path) as f:
                cached = json.load(f)
            if cached:
                print(f"  [linkedin][{i}] skip ({len(cached)} jobs cached)")
                continue
        try:
            await page.goto(url, timeout=60000)
        except Exception as e:
            print(f"  [linkedin][{i}] navigate timeout, skipping: {type(e).__name__}")
            with open(out_path, 'w') as f:
                json.dump([], f)
            continue

        await page.wait_for_timeout(10000 + random.randint(0, 3000))

        # 3-step scroll (IntersectionObserver async, must be separate calls + wait)
        for scroll_js, step in [(JS_LI_SCROLL_1, 1), (JS_LI_SCROLL_2, 2), (JS_LI_SCROLL_3, 3)]:
            try:
                result_str = await page.evaluate(scroll_js)
                scroll_data = json.loads(result_str)
                print(f"    [linkedin][{i}] scroll {step}: {scroll_data.get('withContent', 0)} withContent")
            except Exception as e:
                print(f"    [linkedin][{i}] scroll {step} failed: {e}")
            await page.wait_for_timeout(3000)

        # Extract
        try:
            result_str = await page.evaluate(JS_LI_EXTRACT)
            data = json.loads(result_str)
            jobs = data.get('jobs', [])
        except Exception as e:
            print(f"  [linkedin][{i}] JS extract failed: {e}")
            jobs = []

        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(jobs, f, ensure_ascii=False, indent=2)

        print(f"  [linkedin][{i}] {len(jobs)} jobs -> {os.path.basename(out_path)}")


async def run(work_dir, chrome_port, platform, keyword=None):
    tmp_dir = os.path.join(work_dir, 'tmp')
    os.makedirs(tmp_dir, exist_ok=True)

    # Platform config
    keywords, location = load_config(work_dir, platform)
    urls = build_urls(keywords, platform, location)
    js_map = {
        'seek': JS_SEEK, 'jora': JS_JORA, 'indeed': JS_INDEED,
    }

    # Filter by keyword if given
    if keyword:
        indexed_urls = filter_urls_by_keyword(urls, keyword)
        if not indexed_urls:
            print(f"[{platform}] No URL matches keyword '{keyword}'")
            return
    else:
        indexed_urls = list(enumerate(urls, 1))

    # Checkpoint: skip if all extracted files already exist (full run only)
    if not keyword:
        existing = glb.glob(os.path.join(tmp_dir, f'{platform}_extracted_*.json'))
        if len(existing) >= len(urls):
            print(f"[skip] {platform}: all {len(urls)} extracted files exist")
            return

    # Connect to Chrome via CDP
    print(f"\n[{platform}] Connecting to Chrome on port {chrome_port}...")
    try:
        pw = await async_playwright().start()
        browser = await pw.chromium.connect_over_cdp(f"http://localhost:{chrome_port}")
    except Exception as e:
        print(f"\n[ERROR] Cannot connect to Chrome on port {chrome_port}")
        print(f"  {e}")
        print(f"\n  Start Chrome first: bash scripts/launch_chrome.sh --normal")
        sys.exit(1)

    context = browser.contexts[0]
    print(f"[{platform}] Connected, {len(context.pages)} existing pages")

    try:
        if platform == 'linkedin':
            # Check login first
            test_page = await context.new_page()
            try:
                await test_page.goto('https://www.linkedin.com/feed/', timeout=15000)
                await test_page.wait_for_timeout(2000)
                if '/login' in test_page.url or '/authwall' in test_page.url:
                    print(f"[{platform}] Not logged in, skipping")
                    await test_page.close()
                    return
            except Exception:
                pass
            await test_page.close()

            page = await context.new_page()
            await scrape_linkedin(page, indexed_urls, tmp_dir)
            await page.close()

        elif platform == 'indeed':
            page = await context.new_page()
            await scrape_indeed(page, indexed_urls, js_map[platform], tmp_dir)
            await page.close()

        else:  # seek, jora
            page = await context.new_page()
            await scrape_simple(page, platform, indexed_urls, js_map[platform], tmp_dir)
            await page.close()

    finally:
        await browser.close()
        await pw.stop()

    # Summary
    if keyword:
        files = [os.path.join(tmp_dir, f'{platform}_extracted_{i}.json') for i, _ in indexed_urls]
        files = [f for f in files if os.path.exists(f)]
    else:
        files = glb.glob(os.path.join(tmp_dir, f'{platform}_extracted_*.json'))
    total = 0
    for f in files:
        with open(f) as fh:
            total += len(json.load(fh))
    print(f"\n[{platform}] Done: {len(files)} files, {total} raw jobs")


def main():
    parser = argparse.ArgumentParser(description='Playwright CDP scraper (single platform)')
    parser.add_argument('--work-dir', required=True, help='Repo root directory')
    parser.add_argument('--chrome-port', type=int, default=9222, help='Chrome CDP port (default: 9222)')
    parser.add_argument('--platform', required=True,
                        choices=['seek', 'jora', 'indeed', 'linkedin'],
                        help='Platform to scrape')
    parser.add_argument('--keyword', default=None,
                        help='Only scrape URLs matching this keyword (e.g. "digital marketing")')
    args = parser.parse_args()

    if not os.path.isdir(args.work_dir):
        print(f"[ERROR] Work directory not found: {args.work_dir}")
        sys.exit(1)

    asyncio.run(run(args.work_dir, args.chrome_port, args.platform, args.keyword))


if __name__ == '__main__':
    main()

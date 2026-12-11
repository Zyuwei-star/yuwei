# -*- coding: utf-8 -*-
"""GitHub Actions 每日抓取河南招标信息并生成 GitHub Pages 页面。"""

import html
import json
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"

BASE_URL = "http://hnsggzyjy.henan.gov.cn"
ENDPOINT = BASE_URL + "/EpointWebBuilder/rest/frontAppCustomAction/getPageInfoListNewYzm"
SITE_GUID = "7eb5f7f1-9041-43ad-8e13-8fcb82ea831a"
CATEGORIES = [("002001", "工程建设"), ("002002", "政府采购")]
KEYWORDS = ["信息化", "数字化", "智能化", "云", "数据库", "交调站"]
TZ8 = timezone(timedelta(hours=8))

INCLUDE_RE = re.compile(r"招标|采购|询价|竞争性磋商|竞争性谈判|资格预审|框架协议")
EXCLUDE_RE = re.compile(r"中标|成交|结果|废标|流标|终止|变更|澄清|答疑|合同|公示|征求意见")
CLOUD_REAL_RE = re.compile(r"云计算|云服务|云平台|云端|云资源|云主机|私有云|公有云|混合云|上云|云化|云系统|云架构|云存储|云数据库|云网络|云安全")
CITY_NAMES = ["郑州", "开封", "洛阳", "平顶山", "安阳", "鹤壁", "新乡", "焦作", "濮阳", "许昌", "漯河", "三门峡", "南阳", "商丘", "信阳", "周口", "驻马店", "济源", "哈密", "和田"]


def now_bj():
    return datetime.now(TZ8)


def curl_run(args, timeout=120):
    proc = subprocess.run(
        [
            "curl", "-sS", "-L", "--http1.1",
            "--connect-timeout", "20",
            "--max-time", str(timeout),
            "--retry", "3",
            "--retry-delay", "3",
            "--retry-connrefused",
        ] + args,
        capture_output=True, text=True, encoding="utf-8", errors="ignore",
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip())
    return proc.stdout


def fetch_category(category_num, start_date, end_date):
    data = (
        "siteGuid=%s&categoryNum=%s&kw=&startDate=%s&endDate=%s"
        "&pageIndex=0&pageSize=200&jytype=&YZM=&ImgGuid=&xiaqucode="
    ) % (SITE_GUID, category_num, start_date, end_date)
    raw = curl_run([
        "-X", "POST",
        "-H", "Content-Type: application/x-www-form-urlencoded; charset=UTF-8",
        "-H", "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36",
        "-H", "Referer: %s/jyxx/%s/transaction_notice.html" % (BASE_URL, category_num),
        "--data", data,
        ENDPOINT,
    ])
    return json.loads(raw).get("custom", {}).get("infodata", []) or []


def parse_datetime(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ8)
    except ValueError:
        return None


def fetch_detail_text(url):
    raw = curl_run([
        "-H", "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36",
        url,
    ])
    raw = re.sub(r"<script.*?</script>", " ", raw, flags=re.S | re.I)
    raw = re.sub(r"<style.*?</style>", " ", raw, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", raw)
    return html.unescape(re.sub(r"\s+", " ", text)).strip()


def is_tender_notice(row):
    text = (row.get("categoryname") or "") + " " + (row.get("title") or "")
    return bool(INCLUDE_RE.search(text)) and not bool(EXCLUDE_RE.search(text))


def infer_region(row):
    region = (row.get("xiaquname") or "").strip()
    if region:
        return region
    title = row.get("title") or ""
    for city in CITY_NAMES:
        if city in title:
            return city
    return "省本级" if "河南省" in title else ""


def keyword_hits(title, body=""):
    hits = []
    for kw in KEYWORDS:
        if kw in (title or ""):
            hits.append((kw, "标题"))
    for kw in KEYWORDS:
        if any(h[0] == kw for h in hits):
            continue
        if kw not in (body or ""):
            continue
        if kw == "云" and "工程建设云" in body and not CLOUD_REAL_RE.search(body):
            continue
        hits.append((kw, "正文"))
    return hits


def load_seen():
    path = DOCS / "seen.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
        if isinstance(data, list):
            return {str(x): "1970-01-01" for x in data}
    except Exception:
        pass
    return {}


def build_report(now, window_start, rows, errors):
    lines = [
        "# 河南省公共资源交易中心招标信息简报",
        "",
        "- **执行时间**：%s（GMT+8）" % now.strftime("%Y-%m-%d %H:%M:%S"),
        "- **数据来源**：%s" % BASE_URL,
        "- **检索窗口**：%s ~ %s（最近 24 小时）" % (
            window_start.strftime("%Y-%m-%d %H:%M:%S"), now.strftime("%Y-%m-%d %H:%M:%S")),
        "- **关键词**：%s" % "、".join(KEYWORDS),
        "- **命中公告**：%d 条" % len(rows),
        "",
        "---",
        "",
    ]
    if not rows:
        lines.append("今日未发现符合条件的招标信息。")
    for idx, item in enumerate(rows, 1):
        lines.extend([
            "### %d. %s" % (idx, item["title"]),
            "",
            "- **公告类型**：%s" % item["notice_type"],
            "- **发布时间**：%s" % item["published"],
            "- **地区**：%s" % item["region"],
            "- **命中关键词**：%s" % "、".join("%s（%s）" % h for h in item["hits"]),
            "- **完整链接**：%s%s" % (BASE_URL, item["infourl"]),
            "",
        ])
    if errors:
        lines.extend(["---", "", "## 执行提示", ""])
        lines.extend("- %s" % e for e in errors)
    return "\n".join(lines)


def build_html(now, window_start, rows, errors):
    esc = html.escape
    date_str = now.strftime("%Y-%m-%d")
    items = []
    for idx, item in enumerate(rows, 1):
        url = BASE_URL + item["infourl"]
        items.append(
            "<article class='card'><div class='num'>%d</div><div class='body'>"
            "<a class='title' href='%s' target='_blank' rel='noopener'>%s</a>"
            "<div class='meta'>%s ｜ %s ｜ %s</div>"
            "<div class='tags'>%s</div></div></article>" % (
                idx,
                esc(url),
                esc(item["title"]),
                esc(item["notice_type"]),
                esc(item["published"]),
                esc(item["region"] or "地区未知"),
                "".join("<span class='tag'>%s</span>" % esc(h[0]) for h in item["hits"]),
            )
        )
    if not items:
        items.append("<div class='empty'>今日未发现符合条件的招标信息。</div>")

    history = []
    for i in range(7):
        day = (now - timedelta(days=i)).strftime("%Y-%m-%d")
        history.append("<a href='%s.md' target='_blank' rel='noopener'>%s</a>" % (day, day))

    error_html = ""
    if errors:
        error_html = "<section class='notice'><b>执行提示</b><ul>%s</ul></section>" % "".join(
            "<li>%s</li>" % esc(e) for e in errors
        )

    return """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>河南招标日报 · %s</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f5f6f8;color:#222;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Arial,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.6}
.wrap{max-width:760px;margin:0 auto;padding:20px 16px 48px}
header{background:#fff;border-radius:14px;padding:20px;margin-bottom:16px;box-shadow:0 2px 12px rgba(0,0,0,.05)}
h1{font-size:22px;margin:0 0 6px}.sub{color:#666;font-size:13px}.badge{display:inline-block;background:#eef4ff;color:#2457c8;border-radius:999px;padding:2px 10px;font-size:12px;margin-top:8px}
.card{background:#fff;border-radius:14px;padding:16px;margin-bottom:12px;display:flex;gap:12px;box-shadow:0 2px 12px rgba(0,0,0,.05)}
.num{flex:none;width:28px;height:28px;border-radius:50%%;background:#2457c8;color:#fff;text-align:center;line-height:28px;font-size:13px;font-weight:600}
.body{min-width:0;flex:1}.title{color:#1a4fa0;font-size:15px;font-weight:600;text-decoration:none;word-break:break-all}.meta{color:#777;font-size:12px;margin-top:6px}.tags{margin-top:6px}.tag{display:inline-block;background:#fff2e8;color:#b35b00;border-radius:6px;padding:1px 7px;font-size:12px;margin-right:6px}
.empty{background:#fff;border-radius:14px;padding:28px;text-align:center;color:#777}
section{background:#fff;border-radius:14px;padding:16px;margin-bottom:16px;box-shadow:0 2px 12px rgba(0,0,0,.05)}section h2{font-size:15px;margin:0 0 10px}
.history{display:flex;flex-wrap:wrap;gap:8px}.history a{color:#2457c8;text-decoration:none;font-size:13px;background:#eef4ff;padding:4px 10px;border-radius:8px}
.notice{background:#fff8e6;color:#7a5200;font-size:13px}.notice ul{margin:6px 0 0;padding-left:18px}
footer{text-align:center;color:#999;font-size:12px;margin-top:24px}
</style>
</head>
<body>
<div class="wrap">
<header>
<h1>河南招标日报</h1>
<div class="sub">数据来源：河南省公共资源交易中心 ｜ 关键词：%s</div>
<div class="sub">检索窗口：%s ~ %s（最近 24 小时）</div>
<div class="badge">每天 09:00 自动更新 ｜ 最后更新 %s</div>
</header>
<section><h2>命中公告（%d 条）</h2>%s</section>
%s
<section><h2>历史归档</h2><div class="history">%s</div></section>
<footer>固定链接可收藏到手机桌面，每天打开即为最新结果</footer>
</div>
</body>
</html>""" % (
        date_str,
        "、".join(KEYWORDS),
        window_start.strftime("%Y-%m-%d %H:%M"),
        now.strftime("%Y-%m-%d %H:%M"),
        now.strftime("%Y-%m-%d %H:%M"),
        len(rows),
        "".join(items),
        error_html,
        "".join(history),
    )


def main():
    DOCS.mkdir(parents=True, exist_ok=True)
    errors = []
    now = now_bj()
    window_start = now - timedelta(hours=24)
    start_date = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    end_date = now.strftime("%Y-%m-%d")
    date_str = now.strftime("%Y-%m-%d")

    seen = load_seen()
    raw_rows = []
    ok_categories = 0
    for category_num, category_name in CATEGORIES:
        try:
            rows = fetch_category(category_num, start_date, end_date)
            for row in rows:
                row["_category_name"] = category_name
            raw_rows.extend(rows)
            ok_categories += 1
        except Exception as exc:
            errors.append("%s 栏目抓取失败：%s" % (category_name, exc))

    if ok_categories == 0 and errors:
        print("ERROR: all categories failed; keep previous report")
        for err in errors:
            print("ERROR:", err)
        return

    deduped = {}
    for row in raw_rows:
        key = row.get("infoid") or row.get("infourl")
        if key and key not in deduped:
            deduped[key] = row

    candidates = []
    for row in deduped.values():
        published = parse_datetime(row.get("startdate"))
        if not published or not (window_start <= published <= now):
            continue
        if not is_tender_notice(row):
            continue
        infourl = row.get("infourl") or ""
        if not infourl.startswith("/"):
            continue
        key = row.get("infoid") or infourl
        seen_date = seen.get(key)
        if seen_date and seen_date < date_str:
            continue
        direct_hits = keyword_hits(row.get("title", ""), "")
        candidates.append((row, published, direct_hits if direct_hits else None))

    results = []
    for row, published, hits in candidates:
        if hits is None:
            try:
                body = fetch_detail_text(BASE_URL + row["infourl"])
            except Exception as exc:
                errors.append("详情页抓取失败：%s（%s）" % ((row.get("title") or "")[:30], exc))
                continue
            hits = keyword_hits(row.get("title", ""), body)
        if not hits:
            continue
        results.append({
            "title": row.get("title") or "",
            "notice_type": row.get("categoryname") or row.get("_category_name") or "",
            "published": published.strftime("%Y-%m-%d %H:%M:%S"),
            "region": infer_region(row),
            "hits": hits,
            "infourl": row["infourl"],
            "infoid": row.get("infoid") or row["infourl"],
        })

    results.sort(key=lambda x: x["published"], reverse=True)
    report = build_report(now, window_start, results, errors)
    page = build_html(now, window_start, results, errors)

    (DOCS / ("%s.md" % date_str)).write_text(report, encoding="utf-8")
    (DOCS / "index.html").write_text(page, encoding="utf-8")
    (DOCS / ".nojekyll").write_text("", encoding="utf-8")
    for item in results:
        seen[item["infoid"]] = date_str
    (DOCS / "seen.json").write_text(json.dumps(seen, ensure_ascii=False, indent=2), encoding="utf-8")

    print("matched=%d errors=%d" % (len(results), len(errors)))
    for err in errors:
        print("ERROR:", err)


if __name__ == "__main__":
    main()

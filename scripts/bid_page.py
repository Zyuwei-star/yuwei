# -*- coding: utf-8 -*-
"""
河南招标 · 报名门槛速览  ——  静态网站生成器
抓取 https://zyuwei-star.github.io/yuwei/ 命中公告 + 详情资格要求，
内置规则判断引擎给出"四维/航信"判定，渲染成参考图排版的 index.html。
纯标准库实现，可在 GitHub Actions 中直接运行（无需第三方依赖）。
"""
import os, re, json, html, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone

# 数据源可通过环境变量覆盖（GitHub Actions 中可配置为 Variables）
BASE = os.environ.get("DATA_BASE", "https://zyuwei-star.github.io/yuwei/").rstrip("/") + "/"
ROOT = os.path.dirname(os.path.abspath(__file__))
# 输出目录：GitHub Actions 中设为 docs/bid，即站点子页面 /bid/
SITE = os.path.abspath(os.environ.get("OUTPUT_DIR", os.path.join(ROOT, "..", "docs", "bid")))
DATA_DIR = os.path.join(SITE, "data")
HISTORY_DIR = os.path.join(SITE, "history")
ARCHIVE_DIR = os.path.join(SITE, "archive")
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(HISTORY_DIR, exist_ok=True)
os.makedirs(ARCHIVE_DIR, exist_ok=True)

CST = timezone(timedelta(hours=8))
NOW = datetime.now(CST)
TODAY = NOW.strftime("%Y-%m-%d")

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"}

def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
        for enc in ("utf-8", "gbk", "gb18030"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")
    except Exception as e:
        return f"[抓取失败] {url} -> {e}"

def html_to_text(h):
    t = re.sub(r"<script.*?</script>", " ", h, flags=re.S | re.I)
    t = re.sub(r"<style.*?</style>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n\s*\n+", "\n", t)
    return t.strip()

# ---------------- 解析公告 ----------------
def parse_md(md):
    info = {"window": "", "keywords": "", "exec_time": "", "source": ""}
    for key, pat in [("exec_time", r"执行时间\*\*[:：]\s*(.+)"),
                     ("window", r"检索窗口\*\*[:：]\s*(.+)"),
                     ("keywords", r"关键词\*\*[:：]\s*(.+)")]:
        m = re.search(pat, md)
        if m: info[key] = m.group(1).strip()
    items = []
    for b in re.split(r"###\s+\d+\.\s*", md)[1:]:
        lines = b.strip().splitlines()
        title = lines[0].strip() if lines else ""
        def fld(name):
            mm = re.search(r"\*\*" + re.escape(name) + r"\*\*[:：]\s*(.+)", b)
            return mm.group(1).strip() if mm else ""
        items.append({"title": title, "type": fld("公告类型"),
                      "publish_time": fld("发布时间"), "region": fld("地区"),
                      "hit_keyword": fld("命中关键词"), "url": fld("完整链接")})
    return info, items

def parse_html(page):
    info = {"window": "", "keywords": "", "exec_time": "", "source": ""}
    for key, pat in [("window", r"检索窗口：([^<]+)"),
                     ("keywords", r"关键词：([^<]+)"),
                     ("exec_time", r"最后更新\s*([^<\s]+(?:\s[^<]+)?)")]:
        m = re.search(pat, page)
        if m: info[key] = m.group(1).strip()
    items = []
    for art in re.findall(r"<article class='card'>(.*?)</article>", page, flags=re.S):
        tm = re.search(r"<a class='title' href='([^']+)'[^>]*>(.*?)</a>", art, flags=re.S)
        if not tm: continue
        url, title = tm.group(1), html_to_text(tm.group(2))
        mm = re.search(r"<div class='meta'>(.*?)</div>", art, flags=re.S)
        parts = [p.strip() for p in html_to_text(mm.group(1)).split("｜")] if mm else []
        tags = re.findall(r"<span class='tag'>(.*?)</span>", art, flags=re.S)
        items.append({"title": title, "type": parts[0] if parts else "",
                      "publish_time": parts[1] if len(parts) > 1 else "",
                      "region": parts[2] if len(parts) > 2 else "",
                      "hit_keyword": "、".join(html_to_text(x) for x in tags), "url": url})
    return info, items

# ---------------- 规则判断引擎 ----------------
PLAN_KW = ["招标计划", "意向", "预告", "需求公示"]
RESULT_KW = ["中标", "成交", "结果公告", "候选人"]
INTEL_KW = ["智能化", "弱电", "安防", "监控", "机房", "综合布线", "装修", "消防", "照明", "楼宇"]
SEC_KW  = ["密码", "加密", "电子认证", "信创", "国产化", "安全", "政务云", "AI算力", "算力", "数据库"]
GOODS_KW = ["服务器", "一体机", "设备", "货物", "采购", "交换机", "存储"]

def project_nature(title, text):
    t = title
    if any(k in t for k in PLAN_KW): return "招标计划/意向预告"
    if any(k in t for k in RESULT_KW): return "中标/结果公告"
    if any(k in t for k in INTEL_KW): return "智能化/弱电工程"
    if any(k in t for k in SEC_KW): return "信创/信息安全/数据类"
    if any(k in t for k in GOODS_KW): return "货物/设备采购"
    return "其他信息化项目"

def pick(text, patterns, default=""):
    for p in patterns:
        m = re.search(p, text)
        if m: return re.sub(r"\s+", " ", m.group(1)).strip()
    return default

def judge(item, nature):
    """返回 (四维判定, 四维依据, 航信判定, 航信依据)"""
    title = item["title"]
    q = item.get("qualification", "")
    full = title + " " + q + " " + item.get("detail_excerpt", "")
    # 是否存在特定资质门槛
    has_specific = bool(re.search(r"特定资格|资质证书|专业承包|设计资质|涉密|密码产品|CCRC|安防.*级|CS\d", q))
    consortium = "接受" if "接受联合体" in full and "不接受联合体" not in full else (
                 "不接受" if "不接受联合体" in full else "—")
    item["consortium"] = consortium

    if nature == "招标计划/意向预告":
        return ("跟踪关注", "招标计划/意向预告，尚未开始报名；正式招标公告发布后再评估",
                "跟踪关注", "招标计划阶段，方向契合信创/算力，待正式公告发布后评估")
    if nature == "中标/结果公告":
        return ("不建议", "该项目已发布中标/结果公告，无法参与",
                "不建议", "该项目已发布中标/结果公告，无法参与")

    # 正式招标：四维
    if nature == "智能化/弱电工程":
        sw = ("建议" if has_specific else "建议",
              "建筑智能化设计甲级+电子与智能化专业承包壹级+安防壹级，与项目高度匹配")
    elif nature == "货物/设备采购":
        sw = ("核实", "非设备原厂，需确认设备供货渠道/原厂授权；可承担集成实施部分")
    elif nature == "信创/信息安全/数据类":
        sw = ("不建议", "项目偏信创/密码/数据安全，非公司主业，资质匹配度低")
    else:
        sw = ("建议" if not has_specific else "核实",
              "满足政府采购法22条等通用条件" + ("；特定资质需核对证书" if has_specific else ""))

    # 正式招标：航信
    if nature == "信创/信息安全/数据类":
        hx = ("建议", "CS5+国家安全可靠重点企业+密码/电子认证，与信创/安全方向高度匹配")
    elif nature == "货物/设备采购":
        hx = ("建议" if ("数据库" in title or "服务器" in title) else "核实",
              "CS5/CMMI5，具备数据迁移与集成能力；非设备原厂需厂商合作")
    elif nature == "智能化/弱电工程":
        hx = ("核实", "有专项设计甲级/安防一级，但施工主体资格需核实（多在子公司）")
    else:
        hx = ("建议" if not has_specific else "核实",
              "满足通用条件" + ("；特定资质需核对证书" if has_specific else ""))

    return sw[0], sw[1], hx[0], hx[1]

def enrich(item):
    url = item.get("url", "")
    detail = ""
    if url.startswith("http"):
        # 云端抓取详情设更短超时，避免单条卡住整体；失败不影响主流程
        req = urllib.request.Request(url, headers=UA)
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                raw = r.read()
            for enc in ("utf-8", "gbk", "gb18030"):
                try:
                    detail = raw.decode(enc); break
                except UnicodeDecodeError:
                    continue
            if not detail:
                detail = raw.decode("utf-8", errors="replace")
        except Exception as e:
            detail = f"[详情抓取失败] {e}"
    text = html_to_text(detail) if not detail.startswith("[抓取失败]") else ""
    item["detail_excerpt"] = text[:1500]
    q = ""
    m = re.search(r"(申请人资格要求|投标人资格要求|供应商资格要求|资格要求)", text)
    if m:
        q = text[m.start(): m.start() + 2200]
        nxt = re.search(r"\n\s*[三四五六七八九十]、", q)
        if nxt and nxt.start() > 60: q = q[:nxt.start()]
    item["qualification"] = q.strip()
    # 预算
    item["budget"] = pick(text, [r"预算金额[:：]\s*([^\s元]{1,20}元?)", r"投资估算（万元）[:：]\s*([^\s]{1,12})"]) or "未披露"
    # 截止
    item["deadline"] = pick(text, [r"(?:投标截止时间|递交投标文件)[^。]{0,60}?(\d{4}年\d{1,2}月\d{1,2}日\d{1,2}时\d{1,2}分)"], "详见公告")
    nature = project_nature(item["title"], text)
    item["nature"] = nature
    sw, swb, hx, hxb = judge(item, nature)
    item["sw"] = {"label": sw, "basis": swb}
    item["hx"] = {"label": hx, "basis": hxb}

def enrich_lite(item):
    """归档页用：只按标题做判断，不抓详情，速度快"""
    item["detail_excerpt"] = ""
    item["qualification"] = ""
    item["budget"] = "—"
    item["deadline"] = "—"
    item["consortium"] = "—"
    nature = project_nature(item["title"], "")
    item["nature"] = nature
    sw, swb, hx, hxb = judge(item, nature)
    item["sw"] = {"label": sw, "basis": swb}
    item["hx"] = {"label": hx, "basis": hxb}

# ---------------- 渲染 HTML ----------------
LABEL_CLASS = {"建议": "ok", "跟踪关注": "track", "核实": "check", "不建议": "no"}

def label_html(lbl):
    return f'<span class="pill {LABEL_CLASS.get(lbl,"track")}">{html.escape(lbl)}</span>'

def render(items, info, day_label=None, archive_html=""):
    sw_cnt = {k: 0 for k in LABEL_CLASS}
    hx_cnt = {k: 0 for k in LABEL_CLASS}
    for it in items:
        sw_cnt[it["sw"]["label"]] = sw_cnt.get(it["sw"]["label"], 0) + 1
        hx_cnt[it["hx"]["label"]] = hx_cnt.get(it["hx"]["label"], 0) + 1

    def statline(cnt):
        return " · ".join(f"{k} {cnt.get(k,0)}" for k in ["建议", "核实", "不建议", "跟踪关注"])

    win = info.get("window", "")
    dates = re.findall(r"\d{4}-\d{2}-\d{2}", win)
    win_dates = f"{dates[0]} ~ {dates[1]}" if len(dates) >= 2 else TODAY
    period = "近 2 日" if "24" not in win else "近 24 小时"

    cards = []
    for i, it in enumerate(items, 1):
        fields = [
            ("门槛项", "—" if not re.search(r"特定资格|资质证书|资质要求", it.get("qualification","")) else "有特定资质要求"),
            ("公告阶段", it.get("type", "—") or "—"),
            ("项目性质", it.get("nature", "—")),
            ("公司情况", it.get("qualification","")[:120] if it.get("qualification") else "仅通用报名条件（政府采购法22条+信用记录）"),
        ]
        field_html = "".join(
            f'<div class="kv"><div class="kk">{html.escape(k)}</div><div class="vv">{html.escape(str(v))}</div></div>'
            for k, v in fields)
        meta = " ｜ ".join(x for x in [
            html.escape(it.get("region","")) or "省本级",
            f"预算 {html.escape(it.get('budget','未披露'))}",
            f"发布 {html.escape(it.get('publish_time',''))}",
            f"投标截止 {html.escape(it.get('deadline','详见公告'))}",
            f"联合体 {html.escape(it.get('consortium','—'))}",
        ] if x)
        link = it.get("url", "")
        card = f"""
    <div class="project">
      <div class="ptitle">{i}. {html.escape(it['title'])}</div>
      <div class="verdict-row">
        <div class="vcard"><span class="who">四维</span>{label_html(it['sw']['label'])}</div>
        <div class="vcard"><span class="who">航信</span>{label_html(it['hx']['label'])}</div>
      </div>
      <div class="pmeta">{meta}</div>
      <div class="basis"><b>结论依据（四维）：</b>{html.escape(it['sw']['basis'])}<br><b>结论依据（航信）：</b>{html.escape(it['hx']['basis'])}</div>
      <div class="fields">{field_html}</div>
      <div class="src">公告原文：<a href="{html.escape(link)}" target="_blank" rel="noopener">{html.escape(link)}</a></div>
    </div>"""
        cards.append(card)

    projects_html = "\n".join(cards) if cards else '<div class="empty">本批次无命中公告</div>'

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>南大四维 & 航天信息 · 河南招标报名门槛速览</title>
<style>
*{{box-sizing:border-box}}
body{{margin:0;background:#fff;color:#1f2329;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",Arial,sans-serif;line-height:1.65;-webkit-text-size-adjust:100%}}
.wrap{{max-width:720px;margin:0 auto;padding:22px 18px 60px}}
.eyebrow{{color:#2457c8;font-size:13px;font-weight:600;letter-spacing:.3px}}
h1{{font-size:23px;margin:6px 0 10px;color:#111;font-weight:700}}
.subline{{color:#8a8f98;font-size:12px;line-height:1.7}}
.tip{{border-left:3px solid #2457c8;background:#f7f9ff;color:#555b66;font-size:12.5px;padding:9px 12px;margin:14px 0}}
hr{{border:0;border-top:1px solid #eceef1;margin:20px 0}}
h2{{font-size:15px;margin:0 0 2px;color:#111}}
.h2sub{{color:#9aa0a8;font-size:11.5px;margin:0 0 14px}}
.stats{{display:flex;gap:10px}}
.stat{{flex:1;border:1px solid #eceff3;border-radius:10px;padding:16px 8px;text-align:center;background:#fff}}
.stat .n{{font-size:30px;font-weight:700;color:#111;line-height:1.1}}
.stat .n.g{{color:#1a9c5b}}
.stat .l{{font-size:12px;color:#8a8f98;margin-top:6px}}
.statbar{{display:flex;gap:8px;margin-top:10px;font-size:11.5px;color:#6b7280;flex-wrap:wrap}}
.statbar span{{background:#fafbfc;border:1px solid #eef0f3;border-radius:6px;padding:5px 9px}}
.project{{padding:18px 0;border-bottom:1px solid #f0f1f3}}
.ptitle{{font-size:16px;font-weight:600;color:#1a1a1a;line-height:1.5}}
.verdict-row{{display:flex;gap:10px;margin:12px 0 10px}}
.vcard{{flex:1;border:1px solid #eceff3;border-radius:8px;padding:9px 11px;display:flex;align-items:center;gap:10px;background:#fff}}
.who{{font-size:12px;color:#4b5563;font-weight:600}}
.pill{{font-size:11px;border-radius:5px;padding:2px 8px;font-weight:600;color:#fff;white-space:nowrap}}
.pill.ok{{background:#1a9c5b}} .pill.track{{background:#6b7280}} .pill.check{{background:#d99a1a}} .pill.no{{background:#c0392b}}
.pmeta{{color:#9aa0a8;font-size:11.5px;line-height:1.7}}
.basis{{border-left:3px solid #2457c8;background:#f7f9ff;color:#4b5563;font-size:12px;padding:8px 11px;margin:10px 0}}
.fields{{font-size:12px;color:#4b5563}}
.kv{{display:flex;gap:10px;padding:3px 0}}
.kk{{width:64px;flex:none;color:#9aa0a8}}
.vv{{flex:1;color:#4b5563;word-break:break-all}}
.src{{font-size:11px;color:#9aa0a8;margin-top:10px;word-break:break-all}}
.src a{{color:#2457c8;text-decoration:none}}
.empty{{color:#9aa0a8;font-size:13px;padding:18px 0}}
.histlink{{display:inline-block;margin-top:14px;color:#2457c8;font-size:12px;text-decoration:none;border:1px solid #d7e2f7;border-radius:6px;padding:6px 12px}}
.hrow{{display:flex;justify-content:space-between;align-items:center;padding:10px 0;border-bottom:1px solid #f0f1f3;text-decoration:none;color:#333}}
.hrow .ht{{font-size:13px;color:#1a4fa0;font-weight:600}}
.hm{{font-size:11px;color:#9aa0a8;text-align:right}}
.daygrid{{display:grid;grid-template-columns:repeat(2,1fr);gap:8px}}
.daychip{{display:flex;justify-content:space-between;align-items:center;border:1px solid #eceff3;border-radius:8px;padding:11px 12px;text-decoration:none;color:#333;background:#fff}}
.daychip b{{font-size:13px;color:#1a4fa0}}
.daychip span{{font-size:11px;color:#9aa0a8}}
footer{{margin-top:28px;color:#b0b4bb;font-size:11px;text-align:center;line-height:1.7}}
footer a{{color:#2457c8;text-decoration:none}}
</style>
</head>
<body>
<div class="wrap">
  <div class="eyebrow">投标初筛 · 两家公司并行匹配</div>
  <h1>河南招标 · 报名门槛速览</h1>
  <div class="subline">{day_label or TODAY} 期 ｜ 数据源：河南省公共资源交易中心（省本级+全省各地市）（{win_dates}｜{period}） ｜ 自动生成</div>
  <div class="tip">同一批公告并列两家公司结论：四维 = 南大四维，航信 = 航天信息。每个项目只浏览一次；每天更新同一链接，结论仅供报名初筛，以招标文件为准。</div>
  <hr>
  <h2>今日总览</h2>
  <div class="h2sub">全量搜索命中 {len(items)} 条公告，每条约列两家公司结论</div>
  <div class="stats">
    <div class="stat"><div class="n">{len(items)}</div><div class="l">命中公告</div></div>
    <div class="stat"><div class="n g">{sw_cnt.get('建议',0)}</div><div class="l">四维建议</div></div>
    <div class="stat"><div class="n g">{hx_cnt.get('建议',0)}</div><div class="l">航信建议</div></div>
  </div>
  <div class="statbar"><span>四维 {statline(sw_cnt)}</span><span>航信 {statline(hx_cnt)}</span></div>
  <div class="tip" style="margin-top:14px">当前为<b>最新一批</b>结果；历史各批次均独立留档、不会覆盖。<a href="history/index.html" class="histlink">查看历史匹配记录 →</a></div>
  <hr>
  <h2>逐项目结论</h2>
  <div class="h2sub">每个项目只列一次，横向并列两家公司判定</div>
  {projects_html}
  {archive_html}
  <footer>自动生成 · 结论仅供报名初筛，最终以招标文件原文及证书原件为准<br>数据窗口：{html.escape(win)}</footer>
</div>
</body>
</html>"""

def render_history_index(histories):
    """渲染历史归档列表页：histories = [(batch, count, sw_ok, hx_ok, rel_path), ...] 已按时间倒序"""
    rows = []
    for batch, count, sw_ok, hx_ok, rel in histories:
        rows.append(
            f'<a class="hrow" href="{html.escape(rel)}"><span class="hb">{html.escape(batch)}</span>'
            f'<span class="hm">命中 {count} 条 · 四维建议 {sw_ok} · 航信建议 {hx_ok}</span></a>'
        )
    body = "\n".join(rows) if rows else '<div class="empty">暂无历史记录</div>'
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>历史匹配记录 · 河南招标速览</title>
<style>
*{{box-sizing:border-box}}
body{{margin:0;background:#fff;color:#1f2329;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",Arial,sans-serif;line-height:1.65}}
.wrap{{max-width:720px;margin:0 auto;padding:22px 18px 60px}}
.eyebrow{{color:#2457c8;font-size:13px;font-weight:600}}
h1{{font-size:22px;margin:6px 0 10px;color:#111}}
.tip{{border-left:3px solid #2457c8;background:#f7f9ff;color:#555b66;font-size:12.5px;padding:9px 12px;margin:14px 0}}
.back{{color:#2457c8;font-size:12px;text-decoration:none}}
.hrow{{display:block;padding:12px 0;border-bottom:1px solid #f0f1f3;text-decoration:none;color:#333}}
.hb{{display:block;font-size:14px;font-weight:600;color:#1a4fa0}}
.hm{{display:block;font-size:11.5px;color:#9aa0a8;margin-top:2px}}
.empty{{color:#9aa0a8;font-size:13px;padding:18px 0}}
</style></head><body><div class="wrap">
<a class="back" href="../index.html">← 返回最新速览</a>
<div class="eyebrow">每批次独立留档 · 不被覆盖</div>
<h1>历史匹配记录</h1>
<div class="tip">每天 8:45 / 9:00 / 9:15 每个时间点的匹配结果都会单独存档，可随时回看任意一次已匹配过的公告，不会被新一次更新覆盖。</div>
{body}
</div></body></html>"""

def render_archive_block(days):
    """首页底部的近七天归档区块。days = [(日期, 命中数, 相对链接), ...]"""
    chips = []
    for d, cnt, rel in days:
        chips.append(f'<a class="daychip" href="{html.escape(rel)}"><b>{html.escape(d)}</b><span>{cnt} 条</span></a>')
    chips_html = "\n".join(chips) if chips else '<div class="empty">暂无归档</div>'
    return f"""
  <hr>
  <h2>近七天归档</h2>
  <div class="h2sub">每天查询结果独立留档，点开可查看当天匹配过的全部公告</div>
  <div class="daygrid">
  {chips_html}
  </div>"""

def render_day_page(day, items, info, has_data):
    """单日归档页：复用主排版，补一个返回链接"""
    inner = render(items, info, day_label=day)
    back = '<div style="max-width:720px;margin:0 auto;padding:14px 18px 0"><a href="../index.html" style="color:#2457c8;font-size:12px;text-decoration:none">← 返回最新速览</a></div>'
    if not has_data:
        note = '<div class="tip" style="max-width:720px;margin:0 auto;padding:12px 18px">该日数据源未提供归档，且本地暂无该日运行快照。系统每天运行后会自动累计。</div>'
    else:
        note = ""
    return inner.replace('<div class="wrap">', back + note + '<div class="wrap">', 1)

def build_seven_day_archive():
    """生成近七天每日归档页，返回首页用的 days 列表"""
    days = []
    for i in range(7):
        d = (NOW - timedelta(days=i)).strftime("%Y-%m-%d")
        md = fetch(BASE + d + ".md")
        items, info = [], {"window": "", "keywords": ""}
        has_data = False
        if md and not md.startswith("[抓取失败]") and "命中公告" in md:
            try:
                info, items = parse_md(md)
                for it in items:
                    enrich_lite(it)
                has_data = True
            except Exception:
                has_data = False
        # 数据源没有时，看本地 history 是否有该日快照
        if not has_data:
            snaps = [f for f in os.listdir(HISTORY_DIR) if f.startswith(d) and f.endswith(".json")]
            if snaps:
                with open(os.path.join(HISTORY_DIR, snaps[-1]), encoding="utf-8") as f:
                    payload = json.load(f)
                items = payload.get("items", [])
                for it in items:
                    if "sw" not in it:
                        enrich_lite(it)
                info = payload.get("info", info)
                has_data = True
        page = render_day_page(d, items, info, has_data)
        with open(os.path.join(ARCHIVE_DIR, d + ".html"), "w", encoding="utf-8") as f:
            f.write(page)
        days.append((d, len(items), "archive/" + d + ".html"))
        print(f"  归档 {d}: {len(items)} 条" + ("" if has_data else " (无数据)"))
    return days

def main():
    print(f"[{NOW:%Y-%m-%d %H:%M}] 生成网站 ...")
    page = fetch(BASE)
    md = fetch(BASE + TODAY + ".md")
    if md and not md.startswith("[抓取失败]") and "命中公告" in md:
        info, items = parse_md(md); info["source"] = TODAY + ".md"
    elif not page.startswith("[抓取失败]"):
        info, items = parse_html(page); info["source"] = "index.html"
    else:
        print("数据源抓取失败，保留现有 index.html"); return

    print(f"命中 {len(items)} 条，数据源 {info['source']}")
    for it in items:
        enrich(it)
        print(f"  - {it['title'][:36]} | 四维:{it['sw']['label']} 航信:{it['hx']['label']}")

    # 保存结构化数据（最新）
    payload = {"generated": NOW.strftime("%Y-%m-%d %H:%M:%S %z"), "info": info, "items": items}
    with open(os.path.join(DATA_DIR, "latest.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    batch_id = NOW.strftime("%Y-%m-%d_%H%M")

    # 生成近七天归档页，并把归档区块注入首页
    print("生成近七天归档 ...")
    days = build_seven_day_archive()
    archive_html = render_archive_block(days)

    page_html = render(items, info, archive_html=archive_html)

    # 最新页面（始终指向本批次）
    out = os.path.join(SITE, "index.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(page_html)
    print("已生成:", out)

    # 本批次快照独立留档：history/YYYY-MM-DD_HHMM.html + .json（绝不覆盖历史）
    snap_html = os.path.join(HISTORY_DIR, batch_id + ".html")
    with open(snap_html, "w", encoding="utf-8") as f:
        f.write(page_html)
    with open(os.path.join(HISTORY_DIR, batch_id + ".json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print("已留档快照:", snap_html)

    # 重建历史索引页
    histories = []
    for fn in sorted(os.listdir(HISTORY_DIR), reverse=True):
        if not fn.endswith(".json"):
            continue
        b = fn[:-5]
        try:
            with open(os.path.join(HISTORY_DIR, fn), encoding="utf-8") as f:
                d = json.load(f)
            its = d.get("items", [])
            sw_ok = sum(1 for x in its if x.get("sw", {}).get("label") == "建议")
            hx_ok = sum(1 for x in its if x.get("hx", {}).get("label") == "建议")
            histories.append((b.replace("_", " "), len(its), sw_ok, hx_ok, b + ".html"))
        except Exception:
            continue
    hist_index = os.path.join(HISTORY_DIR, "index.html")
    with open(hist_index, "w", encoding="utf-8") as f:
        f.write(render_history_index(histories))
    print("已生成历史索引:", hist_index, f"({len(histories)} 个批次)")

if __name__ == "__main__":
    main()

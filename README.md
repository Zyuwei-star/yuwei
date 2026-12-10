# 河南招标日报 · GitHub 免费方案

每天由 GitHub Actions 自动抓取河南省公共资源交易网的招标信息，筛选“信息化、数字化、智能化、云”，生成手机友好的日报页面并更新到 GitHub Pages。无需自己的服务器、域名、云函数或邮箱。

## 文件结构

```
.
├── .github/workflows/daily.yml   # 定时任务
├── scripts/daily.py              # 抓取、筛选、生成页面
└── docs/
    ├── index.html                # 手机可访问的日报主页
    ├── YYYY-MM-DD.md             # 每日归档
    ├── seen.json                 # 已推送公告 ID，用于去重
    └── .nojekyll                 # 避免 GitHub Pages 处理下划线文件
```

## 部署步骤

1. 登录 GitHub，新建一个 **Public** 仓库，例如 `henan-tender-daily`。
2. 把本目录里的所有文件上传到仓库根目录，包括隐藏目录 `.github`。
3. 进入仓库 `Settings` → `Pages`：
   - Build and deployment → Source：`Deploy from a branch`
   - Branch 选 `main`，目录选 `/docs`
   - 保存后等待 1 分钟左右。
4. 进入 `Actions` 标签，确认 workflows 已启用。
5. 在 Actions 页面找到「河南招标日报」，点 `Run workflow` 手动跑一次测试。
6. 测试成功后，手机访问固定链接：

```
https://<你的GitHub用户名>.github.io/<仓库名>/
```

例如：

```
https://zhangsan.github.io/henan-tender-daily/
```

## 定时说明

`.github/workflows/daily.yml` 里使用：

```yaml
cron: '0 1 * * *'
```

GitHub Actions 的 cron 使用 UTC 时间，`01:00 UTC = 09:00 北京时间`。

注意：GitHub 定时任务在高峰期可能延迟几分钟触发，不是严格秒级准点。

## 更新与去重

- 每天生成 `docs/YYYY-MM-DD.md`。
- 每天覆盖 `docs/index.html`，所以固定链接打开永远是最新日报。
- `docs/seen.json` 保存已报告过的公告 ID，避免重复出现。
- 页面底部保留最近 7 天归档链接。

## 筛选规则

- 栏目：工程建设 `002001` + 政府采购 `002002`
- 时间：执行时刻前 24 小时
- 保留：招标/采购/询价/竞争性磋商/谈判/资格预审/招标计划/框架协议
- 排除：中标、成交、结果、废标、流标、终止、变更、澄清、答疑、合同、公示、征求意见
- 关键词：信息化、数字化、智能化、云
- 标题未命中时，会打开详情页正文核对
- 仅因“新疆工程建设云”等平台名称出现“云”的，不计入命中

## 停止任务

进入仓库 `Actions` → 选中「河南招标日报」→ `Disable workflow` 即可。

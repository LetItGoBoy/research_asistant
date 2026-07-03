# 呼伦贝尔抖音本地痛点分析助手

采集抖音上呼伦贝尔相关热门视频（标题、互动数据）及评论，用豆包大模型归纳本地用户痛点，
输出可视化分析报告。整体方案见 [PLAN.md](PLAN.md)。

> ⚠️ 本工具仅供研究学习使用。只采集公开内容，不入库评论者昵称等个人信息，
> 内置请求限速。请勿用于商业转售数据。采集建议使用抖音小号。

## 环境要求（Windows）

- Python 3.10 及以上（`python --version` 检查）
- 火山方舟 API Key（[控制台](https://console.volcengine.com/ark) 创建，并开通一个豆包模型）

## 一、首次安装

在项目目录打开命令行（CMD 或 PowerShell），依次执行：

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
```

> 之后每次使用前只需执行 `.venv\Scripts\activate` 激活环境。

## 二、配置

编辑 `config.yaml`：

- `llm.model`：改成你在方舟控制台开通的模型 ID（如 `doubao-seed-1-6-250615`）
  或推理接入点 ID（形如 `ep-xxxx`）
- 关键词、点赞阈值（默认 5000）、采集规模等均可调整

API Key 通过环境变量设置（**不要写进任何文件**）：

```bat
:: CMD
set ARK_API_KEY=你的key
:: PowerShell
$env:ARK_API_KEY="你的key"
```

## 三、使用流程

### 第 1 步：采集（会弹出浏览器，首次需扫码登录抖音）

```bat
python main.py crawl
```

- 首次运行会打开 Chromium 浏览器并显示抖音登录二维码，用抖音 App 扫码登录（建议小号）；
  登录状态保存在 `data/browser_profile/`，之后自动复用
- 采集期间**不要关闭弹出的浏览器窗口**，可以最小化
- 全量采集耗时较长（默认配置约 2–5 小时），中途可随时 Ctrl+C 停止，
  再次运行会自动跳过已采集内容（断点续爬）
- 单次运行最多采集 200 条视频的评论（防风控），如有剩余，再跑一次：
  `python main.py crawl --skip-search`

### 第 2 步：清洗 + 分析 + 报告（需已设置 ARK_API_KEY）

```bat
python main.py all
```

也可以分步执行：

```bat
python main.py clean      :: 过滤广告、纯表情等无效评论
python main.py analyze    :: LLM 逐条标注 + 痛点归纳（运行前会打印 token 预估）
python main.py report     :: 生成报告
python main.py export     :: 导出 Excel 原始数据
```

### 产出文件（都在 `data/` 目录）

| 文件 | 说明 |
|---|---|
| `report.html` | 痛点分析报告（浏览器打开，含痛点排行、典型评论、本地vs游客对比） |
| `report.md` | 报告的 Markdown 版 |
| `export.xlsx` | 视频 + 评论原始数据（含逐条标注结果），可人工抽查 |
| `douyin.db` | SQLite 数据库（全部数据） |

## 常见问题

**Q: 浏览器打开后一直停在登录页？**
扫码后如果页面没跳转，手动点一下页面空白处；程序最长等 5 分钟。

**Q: 采集中途报错/被限流怎么办？**
Ctrl+C 停止，等 1–2 小时后重新运行 `python main.py crawl --skip-search`，
已采集的数据不会丢失。如频繁出现验证码，说明账号被风控，建议换号或隔天再试。

**Q: 分析跑到一半断了？**
直接重新运行 `python main.py analyze`，已标注的评论会自动跳过。

**Q: LLM 报 401/404 错误？**
401 = ARK_API_KEY 未设置或不对；404 = `config.yaml` 里的 `llm.model`
与你控制台开通的模型不一致。

**Q: 想只分析本地人的评论？**
把 `config.yaml` 里 `analysis.only_local_ip` 改为 `true`（默认全量分析并
输出本地 vs 游客对比，建议保持默认）。

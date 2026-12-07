# ATV & UTV Tracker V0.1
全球 ATV / UTV 市场情报试验版。。

## 云端部署（GitHub 免费公共仓库）
1. 创建 public 仓库 `atv-utv-tracker`，默认分支 main。
2. 解压 ZIP，将其中所有文件（包括隐藏目录 `.github`）提交至仓库根目录。建议 GitHub Desktop 或 git 命令，以确保隐藏目录存在。
3. 仓库 Settings > Pages > Build and deployment > Source 选择 GitHub Actions。
4. Actions > Update and publish ATV & UTV Tracker > Run workflow。若 Actions 未启用先启用。
5. 首次工作流成功后，访问 `https://你的GitHub用户名.github.io/atv-utv-tracker/`。
6. 此后每6小时定时执行。GitHub 调度可能延迟；公共仓库60天无活动可能停用调度。工作流失败时检查日志；可手动重跑。

仓库、新闻数据和网页均公开。不得保存内部客户资料。公共仓库标准运行器免费；注意 GitHub 限额和服务条款。

## Windows 本地测试
- 仅浏览：双击 `site/index.html`，初始为零记录。单独提供的 Demo HTML 为虚构数据的界面演示。
- 需 Python 3.11 或 3.12。PowerShell 切换到项目根目录后：
  `python tracker.py --no-translate`
- 安装翻译依赖（第一次下载较大）：
  `python -m pip install "torch>=2.6,<3" --index-url https://download.pytorch.org/whl/cpu`
  `python -m pip install -r requirements.txt`
  `python tracker.py`
- 双击 `site/index.html` 浏览结果。

## 采集与翻译
`config.json` 定义23 个 Google News RSS 查询、地区、语言、企业和分类关键词。新闻仅保存标题、来源、链接和时间，不抓取全文。来源范围标签是查询范围，不是自动地理定位。RSS语言是查询版面语言，偶尔可能与实际标题语言不一致。完全一致的标准化标题或URL去重，暂不做跨语言语义去重。采集历史不自动删除；后期数据大时需按时间分片。Google News 覆盖率、可用性无保证。

翻译使用 `facebook/m2m100_418M` (MIT, https://huggingface.co/facebook/m2m100_418M)，仅对缺失译文的标题做处理；每次最多160条，超出的留待下次。翻译失败保留原文并在网页显示待翻译。翻译可能误译企业名、专业术语与数字。模型首次下载及运行耗时未测。暂不翻译全文。

数据：`data/archive.json` 保存历史；`site/` 保存展示数据、CSV、RSS。页面显示查询与翻译错误。未采用第三方付费 API。GitHub Pages 静态网站不是带认证的商业后台。

## 验证边界
已进行本地离线合成RSS解析、标题去重、分类和导出测试。真实 Google News 网络采集、模型下载、真实翻译与 GitHub Actions 部署必须在用户环境首次验证。

## 行业范围
仅 ATV 与 UTV（含 SSV / SxS 等同义搜索词），全动力类型及全排量。价格新闻不等于结构化实时报价数据库；市场数据新闻不等于完整的销量统计。区域标签表示采集版面而非已验证事件地点。多语言搜索可能产生同词异义的噪声，首次实采后需调整配置。

## 每日来源覆盖（2026-12）

- 分享地址不变。每天 08:41（北京时间）独立触发一次，11:41 仅作同日补采；手动或明确的发布提交可单独执行。
- 重点市场官方品牌、进口商及相关统计／监管来源设为每日站点查询；对选定的地区官网、协会、采购公报和主办方加直接访问。其余站点按北京时间日期分四组轮查；遇到漏跑时，下一轮额外补一个漏掉的组，不恢复六小时频率。
- Google 新闻用于发现，不把查询版面当实际市场。采购公告可从结构化公报目录和原文页定位；活动日期独立保存，不冒充发布日期。未验证的招标附件、成交或客流不补写。
- 「采集诊断」及信源 CSV 区分有返回、已查无返回、访问失败、本轮未查；不是市场全覆盖承诺。

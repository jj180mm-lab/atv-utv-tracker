# 俄罗斯固定来源 V1｜安装与验收

这是现有全球情报台的增量修改。保留原全球检索规则，在首页单独增加「俄罗斯｜固定来源核查」。不会补写历史归档，也不会更改既有日报和俄罗斯周报。程序在下次采集生成带新栏目数据的页面。

## 改了什么

- 直接检查 AWM-Trade 新闻及经销商动态、AODES MDV 促销目录和 Pathcross 条款、VOGERUS XWolf 活动条款。两条此前未进候选档案的俄罗斯促销和骑行，在公开现场网页复测中均能识别。
- 新增 F7、Segway、HISUN、雅马哈、本田、Ladoga Trophy 和三家法规发布站的站内搜索项；它们仍依赖搜索索引，不等于这些站点已经建立稳定直抓。法规搜索结果要人工区分草案、发布和生效。
- 首次建立基线不当作当天新增；之后显示新出现的活动链接和两张固定活动页的金额、条款日期、条件变化。金额是页面出现的数字，不自动匹配车型、不当作成交价。页面无法访问或结构变化则标未能核查，保留最后成功记录。此版本没有承诺覆盖每家门店、跟踪库存或自动识别所有新促销详情。

## Windows：不用逐文件改

桌面版 GitHub 中先 Fork 原仓库到你的账号（如果是你自己的仓库，建议先用 Fork 或测试仓库，不直接试生产）。在 GitHub Desktop 中 Clone 你自己账号下的仓库，在本地仓库文件夹打开终端，把下载的补丁复制进去。执行：

```powershell
git apply --check .\ATV_Russia_V1.patch.txt
git apply .\ATV_Russia_V1.patch.txt
python -m unittest discover -s tests -v
```

如第一条命令报错，不执行后两条：通常是仓库版本不同或终端没开在仓库根目录。基线为公开 `main` 提交 `35e4e91`。第一条和第二条成功时可能没有任何输出。回到 GitHub Desktop，检查变更清单；只提交代码文件，不要把下载的 `ATV_Russia_V1.patch.txt` 也勾进去。提交后 Push 到**自己的测试仓库**。你若有原仓库写权限，可以改用新分支，但不要在原仓库的新分支直接运行关联系统部署的工作流。

## 在你自己的 Fork 验收

1. 进 Fork 的 Settings → Pages，把 Source 选为 GitHub Actions。Fork 的定时任务默认不启用；如页面提示，启用 Workflows。
2. Actions → Update and publish ATV & UTV Tracker → Run workflow，选 Fork 内含补丁的分支。检查 `Test Russia source checks`、采集、部署均成功。如只想测试、不想持续运行，完成后关闭 Fork 的该工作流。
3. 打开自己的 Pages 地址，首页核对新栏目及 5 个固定页面状态。首次或页面不变时不应出现虚假的新促销。重点核对 AWM-Trade 经销商列表里有 ATVARMOR 骑行，AODES MDV 促销目录里有 Pathcross，活动期限以原站为准。保留之前线上页面，直到你愿意切换到新版。
4. 通过后再考虑向原仓库提交 Pull Request（不直接改原仓库）。自己的 Fork 可以长期保留独立地址。

本地改动未上传，未启用你账户的工作流，也未改动现有日报来源。原仓库和 Fork 上的 Actions 是否有相同的站点可达性，要以上线后的检查状态为准。

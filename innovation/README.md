# 发现页

正式页由 `publish_master.py` 和 `refresh_public_views.py` 调用 `innovation.subpage.build`，复用同一批次的导航、公司目录和已核实档案。页面先渲染内嵌快照，再请求主线公开目录。只有结构合格、时间更新的目录能替换快照。正在阅读时由用户选择更新。旧收藏和链接沿用产品 ID。

## 自动更新

GitHub Actions 的 `innovation.yml` 以北京时间 06:10、18:20 唤醒，实际执行受运行器排队影响。`schedule.json` 设置各来源的周期，星期一为 0。按实际运行日和时段去重，手动触发也只检查到期来源。单源失败保留上次成功时间和数据，在运行摘要与网页「来源与更新」中可见。只有 `innovation/catalog.json` 随采集提交。发现采集不触发融资采集或 Pages 重建。

- GitHub 每天记录原榜，周一额外存周榜。日榜、周榜分别保留最近 14、8 期。相邻快照间隔不符时不显示升降。仓库离榜后保留检索和收藏。排名来自原顺序，增星来自对应周期的字段。
- Product Hunt 每天早晚取公开 Atom 和前一完整太平洋榜日。官方榜须通过日期、原始序号、链接、数量及积分校验。若未通过，尝试 [ViggoZ 的公开社区数据](https://github.com/ViggoZ/producthunt-daily-hot)，仅取产品名、原链接、发布日和票数，按票数排序并另列。文件名日期与记录的发布日不同，以记录字段检查归属。发布订阅不参与排名。同一产品的新发布单独保留。首批官方榜来自 2026-12-20 与 21 日公开页面的采集时结果，分数后续可能调整。
- Indiegogo 每日调用[官方公开 API](https://help.indiegogo.com/article/616-indiegogo-public-api)，按科技关键词选取项目并识别旧站路径。Kickstarter 周一、三、五尝试公开科技项目列表。支持人数保留每项目最近 16 次不同日期的观察，只比较七天内有效的两个端点。金额保留原币，未取得该项目新数据时保留原观察日期。
- CES 采用 2027 届公布的完整目录，11 月至次年 1 月每天，其余每周一。换届需同时更新采集目录、奖项规则和页面届次。红点每周二、iF 每周四检查公开作品目录，属于选集。遇到访问验证不尝试绕过。
- `editorial.json` 保存人工中文说明，匹配原链接与原名。其他公开英文摘要用离线 Argos 英中模型增量翻译。模型摘要通过文件校验后才加载，机译显示标记，可在详情核对原文。模型不可用时保留原文。公司关联只使用构建时的已核实记录。

## 本地检查

从仓库根目录运行。Python 依赖和模型下载地址见工作流。浏览器检查使用 Playwright，CHROME 可指定浏览器。

```sh
python -m unittest discover -s innovation
node --check innovation/app.js
node --check innovation/live.js
python innovation/subpage.py public
node innovation/check.cjs http://127.0.0.1:8031/
```

本地页面目录需有本批次 index.html、investor-desk.css 和 records。对外发布沿用原页面发布和验收流程。单独检查页面不能替代线上验收。

### Kickstarter 备用观测

官方科技项目列表不可用时检查 [Kicksonar 公开项目表](https://kicksonar.com/projects) 的首屏科技项目。只接受当天、完整 20 行、列名一致的公开表。按 Kickstarter 原项目链接、项目名和发起人核对已有项目。每条备用数据标示 Kicksonar，并保留原表约数和来源地址。约数不用于金额差分，不猜测原币或达标率。更新中断或项目未出现在选集时保留原观察日期。

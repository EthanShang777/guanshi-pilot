# 公司官网检索与盲测

## 分工和口径

日更现有的 website_index.py 仍可读融资原文、项目目录和发行人资料。通用搜索在托管环境可能限流或返回重定向。批处理允许把检索与目标站核验分开运行。GitHub Actions 没有内置 Codex 联网工具，不能把联网工具实验的召回率当作定时任务命中率。

每个批次的 names.json 仅含公司 ID、name 和 legal，可附 year。待测组不得传官网、候选域名、简介、来源链接或分类结果。相同已知官网必须分到同一组，按 ID 固定分组，先冻结规则和预测再对照留出组。评分只忽略前缀 www 和域名大小写，不自动合并同一公司的多个站点。

## 批次处理

1. 选取目录 B，以独立批次保存。使用 site_history.py 传入原始 records 目录、同版验收目录、样本数和 names.json 路径。验收目录需含 company-coverage.json、recent-financing-company-audit.json、website-progress.json 和由同一版本分片合并的 facts.json。确认验收版本和候选档案身份，再查找官网。
2. 本机可运行 `python3 site_search.py "$B/names.json" "$B/local"`。每站点独立限速，遇到 202、403、429 或连续失败即停。不要借助代理、轮换地址或账户重试。第二轮全称查找可在同一命令后追加 so-legal。
3. 在有公开网页检索工具的环境下，可用 site_search_web.mjs 的 searchNames 适配器。调用方传入只读查询函数和写入结果的回调。查询函数接收 search_query 和 response_length，返回网页搜索文本。每个检索轮次按行写入独立文件 local/web0.jsonl、local/web1.jsonl、local/web2.jsonl。每行含 id 和 pages。工具不可用时明确记录缺少该渠道。候选域名和原始搜索正文不写入仓库。
4. 运行 `python3 site_batch.py prepare "$B"`。检查候选数量、输入完整性、同域名大量重复、来源受限或空结果。每批最多 500 家。正式核查用 `python3 site_batch.py dispatch "$B"` 触发只读 website-probe.yml，只传入公开名称、ID 和候选主机名，禁传正文和答案。回执的输入必须和同批文件一致。
5. 确认工作流成功、版本正确，使用 `gh run download "$RUN" -n probe -D "$B"`。执行 `python3 site_batch.py compile "$B" --run "$RUN"`。任何遗漏的档案或未完成的候选核验都应停止导入。predictions.json 供复核，accepted.json 仅收录首选和严格主体证据一致、没有其他主体域名冲突、核查页可读取且含完整名称的结果。目录命中、摘要、品牌相同和高分均不能单独作为官网入库依据。
6. 逐项抽查新增域名和来源，确认无冲突后将 accepted.json 纳入 website-batches 目录，以运行编号命名。日更构建时检查主体摘要、来源域名、日期和证据摘要，保留现有链接，原始融资事件和公司归属不变。按既有覆盖检查与线上回读流程验收，确认历史新增和旧官网都已保留。

## 结果分层

首选和前三候选分别统计。高分候选按检索轮次、一二名分差和分值筛出，仅供复核。主体核实还要访问目标站，批量导入进一步要求版权或运营主体证据。名称正样本上的准确率不代表历史档案一定有网站，也不能证明未收录网站的企业不会被误配。使用不同样本和来源时分别报告。

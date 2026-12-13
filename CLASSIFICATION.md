# 公司产品分类自动核查

## 范围与触发

`Verify company product classifications` 在公开日更成功后运行，也每四小时运行一次。
默认覆盖人工智能、机器人与自动化，以及具身专题中归属其他行业的公司，按现有 canonical ID 去重。
`--roots all` 可将同一流程用于全部行业。

每次完整读取十六个公司索引分片、身份索引与具身专题，再更新持久队列。
任一必要分片读取失败时，保留上次队列，不把缺失公司当作移出覆盖范围。
`answer-classification-inputs.json` 记录各公司原始身份与来源的摘要；新增公司、来源变化、规则更新会重新排队。
该摘要排除自动分类结果及自动生成的研究事实，防止结果反复触发自身。

## 核查与证据

优先使用现有名称来源、原始研究资料和披露链接；不足时使用现有研究服务的模型与联网检索。
模型只提出候选产品，程序另行获取原文，校验引句、主体绑定、产品交付关系和受控目录。
产品、技术、场景、形态与商业模式分别核对。多项业务保留各自依据，不推断收入排序或主营。
产品披露成立不代表性能、收入、客户数量或市场份额已验证。

分类结果使用 `verified`、`multi_business`、`taxonomy_gap`、`evidence_gap`、
`identity_conflict`、`source_conflict`、`fetch_error` 等状态。公开视图同时保留原记录措辞。
复核失败时，已核准结果可沿用，但必须显示本次失败状态和上次实际核验时间。
正常结果三十天后复核；抓取失败按退避时间重试；原始资料更新可提前触发。

## 持久状态与请求恢复

状态存放于 `codex/company-classification-state` 分支的 `classification-state.json`。
每次付费请求前先持久记录预算预留，请求返回后立即持久记录 response ID。
预算按北京时间计算，每日最多 48 个新模型请求；每批最多处理 8 个新候选，已有响应回读不占新处理名额。
原文没有变化时复用已完成的候选结果，再校验原文，避免重复检索。

调用中断且没有 response ID 时，将该请求记为 `unknown_outcome`，不盲目重复付费调用，其他公司继续。
缺少密钥、模型不可用、鉴权或额度错误作为服务故障记录；恢复时先重试原故障对象，不让故障轮流污染全部公司。
状态推送失败会停止新的模型请求。干净的 Git 暂存区不能替代远端持久化确认。

## 发布

公开结果写入主分支 `company-classifications.json`。`apply_to_records` 将核准产品增量投影到公司档案，
行业索引、具身专题、公司页与赛道页读取同一份结果。原公司 ID、原业务标签和融资历史不改写。

发布只使用已有成功 Pages artifact，显式传入 `daily.yml` 的 `published_run`，并由既有发布流程比对在线 manifest。
找不到匹配快照时保留结果并等待重试，不退回融资采集或写入路径。
分类触发的页面刷新不反向触发分类任务，避免工作流循环。
发布源摘要与在线 `records/company-classifications.json` 的 `sourceHash` 相符后，才视为结果已上线。

## 验证

```bash
python3 -m unittest test_company_classification test_classification_worker test_classification_publication test_industry_taxonomy test_embodied_taxonomy test_research_flow test_company_names
node --test test_industry_products.cjs test_industry_matrix.cjs answer-work.test.cjs
```

测试使用固定网络与模型替身，不发真实 API 请求。
实际运行报告和精确队列随每次 Actions 执行保存，可核对覆盖数量、核准数量、失败原因和当天调用次数。

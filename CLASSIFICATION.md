# 公司产品分类自动核查

`Verify company product classifications` 读取观势公开公司分片，在日更成功后和每四小时运行一次。按全部行业的规范公司 ID 去重。身份索引或必要分片缺失时保留上次断点。公司身份、原始来源指纹或规则变更会将该公司重新排队。工作流及命令行无需模型、搜索服务或密钥。

## 原文与分类

已有主体档案、历史核验原件和研究来源提供入口。仅以能绑定主体的官网产品资料或监管公开披露核准产品。规则使用已有受控赛道词表，同时校验明确产品表述、所属主体及原文短引句。融资报道中的提及、媒体转述和来源无法定位的公司均可留作待核。原已核结果遇到同名、分类冲突或来源不可读时沿用。

网页仅按档案中的公开来源、已注明的官网链接和同官网产品链接读取。限制读取数量、时长和大小。接口、搜索路径及带访问凭据的链接在请求前拦截，跳转使用同样的检查。

## 断点与发布

`codex/company-classification-state` 的 `classification-state.json` 保存覆盖清单、轮询位置、核验与待核原因。每八家以及批次结束持久化一次。新入队优先，未处理公司随批次推进。已核结果定期复核，抓取失败退避，来源或词表变化可提前触发。

只有分类文件进入既有 Pages 发布入口。已上线的分类文件无需再次发布。按实际 Pages 成功部署时刻选择已有快照，并由日更验证线上清单，保留原公司、融资、基金、LP 和日更队列。未处理或缺证的新增主体保存在待核状态，避免把全量队列写入前台。

## 验证

在原工作流手动运行时选择 `verify_only`，真实抓取公开来源并保留结果和报告，不推送断点或发布。默认运行按既有断点续跑。

```bash
python3 -m unittest test_company_classification test_classification_worker test_classification_publication test_industry_taxonomy test_embodied_taxonomy test_research_flow test_company_names
node --test test_industry_products.cjs test_industry_matrix.cjs answer-work.test.cjs
```

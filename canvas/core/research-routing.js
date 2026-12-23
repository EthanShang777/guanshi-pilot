// This only sets bounded retrieval policy. The model handles semantic research;
// these recognizers neither certify completeness nor route to extra model calls.
const companyScan = /(?:哪些|代表|盘点|名单|图谱).{0,20}(?:公司|企业|团队|项目)|(?:公司|企业|团队|项目).{0,20}(?:有哪些|名单|盘点|图谱)|(?:which|what|leading|representative|list|landscape).{0,40}(?:companies|startups|labs)/i;
const currentInformation = /(最新|最近|目前|现在|现状|融资|估值|上市|收购|营收|业绩|新闻|动态|竞争对手|竞品|哪些.{0,16}(公司|企业|项目)|(公司|企业|项目).{0,16}(有哪些|名单|比较|对比|做什么|进展)|latest|current|funding|valuation|competitors|companies|today)/i;
const opportunityResearch = /(?:赛道|行业|市场|方向|产业|商业|生意|创业|投资).{0,50}(?:机会|空间|成立|可行|前景|格局|竞争|研究|分析|壁垒)|(?:研究|分析|判断|比较).{0,50}(?:赛道|行业|市场|产业|创业|商业模式)|(?:公司|企业|软件|产品|平台).{0,30}机会|创业空间|创业机会|投资机会|商业化机会|竞争格局|(?:market|sector|industry|startup|investment).{0,50}(?:opportunit|viab|landscape|outlook|competit)|(?:opportunit|viab).{0,50}(?:market|sector|industry|startup|business)/i;
const transformationOnly = /^(?:(?:请你?|帮我|麻烦你?|能否|可以)\s*)*(?:翻译|润色|改写|校对|translate\b|rewrite\b|proofread\b)/i;
const stableConcept = /^(?:(?:请你?|帮我|麻烦你?)\s*)*(?:(?:什么是|何谓|解释(?:一下)?|定义(?:一下)?)[\s“"']*(?:商业模式|竞争格局|投资机会|创业机会|机会成本)(?:[”"'？?。，,]|$|的概念|这个概念)|(?:商业模式|竞争格局|投资机会|创业机会|机会成本)(?:是什么|的定义|什么意思))|^(?:what is|define|explain)\s+(?:a |the )?(?:business model|opportunity cost)\b/i;

const DISCOVERY_PLAN = '本轮名单扫描先发现不同实体，再深读核验：用中英文技术标签/常见别称，以及任务/产出描述两个不同入口发现参与者，单独检查近期成立、正式亮相、创始团队创业和融资公告；近期论文不等于已检查新团队。不要先反复深读熟悉公司的多个页面。按产品、客户与交易边界区分直接参与者、相邻路线和基础设施，同一实体的重复页面不能代替覆盖，不宣称名单穷尽。';
const OPPORTUNITY_PLAN = '本轮检索服务于机会与格局判断。根据本题的目标结果、系统边界和竞争解释，优先查能区分解释、检验关键传导条件或推翻当前倾向的事实；具体证据类型由本题决定，不照行业清单检索。核对比较条件与实际验证范围，按用户范围覆盖代表主体及不同市场。发布、功能和融资材料不能代替机制或结果证据。检索上限到达后，仍未解决的关键关系应就近标明未决及其影响，不以公司目录或泛泛风险补齐。查询只用必要公开信息，不传出私人材料。';

export function researchSearchPlan(payload) {
  if (payload.mode !== 'discuss' || payload.searchMode === 'off') return { kind: 'none', required: false, instructions: '' };
  const prompt = payload.prompt.trim();
  const directTask = transformationOnly.test(prompt) || stableConcept.test(prompt);
  const scan = !directTask && companyScan.test(prompt);
  const opportunity = !directTask && opportunityResearch.test(prompt);
  return {
    kind: opportunity ? 'opportunity' : scan ? 'company-scan' : 'general',
    required: payload.searchMode === 'on' || (!directTask && (opportunity || scan || currentInformation.test(prompt))),
    maxToolCalls: opportunity || scan ? 6 : 4,
    instructions: [opportunity ? OPPORTUNITY_PLAN : '', scan ? DISCOVERY_PLAN : ''].filter(Boolean).join('\n'),
  };
}

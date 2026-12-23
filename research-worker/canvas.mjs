// Canvas data stays in the browser. Production holds only the verifier for the
// owner's random device activation file. No public caller can spend this quota.
const verifier = '2e8b8204bdee0c939a2e33344264590a85dd99633f9a9b4faea2621bf421ab85';
const site = 'https://ethanshang777.github.io';
const cors = {
  'Access-Control-Allow-Origin':site, 'Access-Control-Allow-Methods':'GET,POST,OPTIONS',
  'Access-Control-Allow-Headers':'Authorization,Content-Type', 'Cache-Control':'no-store',
  'Vary':'Origin', 'X-Content-Type-Options':'nosniff'
};
const json = (body,status=200) => Response.json(body,{status,headers:cors});
const fail = (status,code) => json({error:{code}},status);

export async function canvas(req, env) {
  if (req.headers.get('Origin') !== site) return fail(403,'origin');
  if (req.method === 'OPTIONS') return new Response(null,{headers:cors,status:204});
  const access = /^Bearer ([0-9a-f]{64})$/.exec(req.headers.get('Authorization') || '');
  if (!access) return fail(401,'device');
  const digest = await crypto.subtle.digest('SHA-256',new TextEncoder().encode(access[1]));
  const hash = Array.from(new Uint8Array(digest),n=>n.toString(16).padStart(2,'0')).join('');
  if (hash !== verifier) return fail(401,'device');
  if (req.method === 'GET') return json({ready:Boolean(env.OPENAI_API_KEY)});
  if (req.method !== 'POST') return fail(405,'method');
  if (!env.OPENAI_API_KEY) return fail(503,'unavailable');
  const size = Number(req.headers.get('Content-Length'));
  if (!size || size > 19*1024*1024) return fail(413,'input_too_large');
  if (!(await env.LIMIT.limit({key:'canvas'})).success ||
      !(await env.GLOBAL.limit({key:'site'})).success) return fail(429,'rate_limit_exceeded');
  const data = await req.json().catch(()=>null);
  if (!data) return fail(400,'invalid_json');
  try {
    if (!Array.isArray(data.input) || typeof data.instructions !== 'string' ||
        data.model !== 'gpt-6.3-astra' || !Array.isArray(data.tools) || data.tools.length > 2 ||
        !data.tools.every(t=>t.type==='web_search' || (t.type==='function' &&
            ['emit_knowhow_candidates','emit_knowhow_graph'].includes(t.name)))) return fail(400,'invalid_request');
    const body = {
      model:data.model, instructions:data.instructions, input:data.input,
      tools:data.tools, tool_choice:data.tool_choice, parallel_tool_calls:false,
      reasoning:{effort:'low'}, max_output_tokens:32768, stream:true, store:false,
      ...(data.tools.some(t=>t.type==='web_search') ? {
        include:['web_search_call.action.sources'], max_tool_calls:data.max_tool_calls===6?6:4
      } : {})
    };
    const response = await fetch('https://api.openai.com/v1/responses',{
      method:'POST',headers:{Authorization:'Bearer '+env.OPENAI_API_KEY.trim(),'Content-Type':'application/json'},
      body:JSON.stringify(body), redirect:'manual'
    });
    if (response.status >= 300 && response.status < 400) return fail(502,'unexpected_redirect');
    if (!response.ok) {
      const detail = await response.json().catch(()=>null);
      return fail(response.status, detail?.error?.code || 'model_http_error');
    }
    if (!response.headers.get('Content-Type')?.includes('text/event-stream')) return fail(502,'invalid_stream');
    return new Response(response.body,{headers:{...cors,'Content-Type':'text/event-stream; charset=utf-8'}});
  } catch (error) { return fail(502,error instanceof TypeError ? 'transport_error' : 'worker_error'); }
}

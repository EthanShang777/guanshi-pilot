export const researchEndpoint = 'https://guanshi-company-research.guanshi-pilot.workers.dev/canvas';
const key = 'guanshi.canvas.access.v1';
export function researchAccess() {
  try { return localStorage.getItem(key); } catch { return null; }
}
export function disconnect() { localStorage.removeItem(key); }
export async function activate(file) {
  if (!file || file.size !== 64 || !file.name.endsWith('.canvas-access')) throw Error('请选择观势研究.canvas-access 文件。');
  const token = await file.text();
  if (!/^[a-f0-9]{64}$/.test(token)) throw Error('启用文件格式不正确。');
  const response = await fetch(researchEndpoint, {
    credentials: 'omit', redirect: 'error', headers: {Authorization:'Bearer '+token},
    signal:AbortSignal.timeout(12000)
  });
  if (!response.ok || !(await response.json()).ready) throw Error('研究服务暂未连接，请检查启用文件后重试。');
  localStorage.setItem(key, token);
}

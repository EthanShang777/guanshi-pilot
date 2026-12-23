import { build } from 'esbuild';
import { copyFile, readFile, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';

await build({
  entryPoints:['src/main.jsx'], outfile:'assets/studio.js', bundle:true, minify:true,
  platform:'browser', target:'es2022', format:'iife', jsx:'automatic',
  external:['fs','path','crypto'], legalComments:'external',
  define:{'process.env.NODE_ENV':'"production"'}
});
await copyFile('node_modules/sql.js/dist/sql-wasm.wasm','assets/sql-wasm.wasm');
await copyFile('node_modules/sql.js/LICENSE','assets/LICENSE.txt');
let html = await readFile('index.html','utf8');
for (const file of ['studio.js','studio.css']) {
  const digest = createHash('sha256').update(await readFile('assets/'+file)).digest('hex').slice(0,12);
  html = html.replace('canvas/'+file, 'canvas/'+file+'?v='+digest);
}
await writeFile('assets/canvas.html', html);

// Run with node tools/build-sector-robot.mjs [node_modules] after installing
// three@0.179.1 and esbuild@0.28.2. Pages serves the checked-in module offline.
import {createRequire} from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
const base=path.resolve(process.argv[2]||'node_modules');
const load=createRequire(import.meta.url);
const bundler=load(path.join(base,'esbuild'));
bundler.buildSync({entryPoints:['sector-robot.mjs'],outfile:'sector-robot.js',
  format:'esm',platform:'browser',target:'es2020',bundle:true,minify:true,nodePaths:[base],
  banner:{js:'/*! Guanshi sector model. Three.js r179, MIT, see three-LICENSE.txt */'}});
// Trim whitespace in the bundled GLSL strings for clean source-control diffs.
const file='sector-robot.js';
fs.writeFileSync(file,fs.readFileSync(file,'utf8').replace(/[ \t]+$/gm,''));

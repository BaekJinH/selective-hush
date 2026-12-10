import { build } from 'esbuild';
import { createHash } from 'node:crypto';
import { cp, readFile, writeFile, mkdir, readdir, mkdtemp, rename, rm } from 'node:fs/promises';
import path from 'node:path';
import { zipSync } from 'fflate';
import { stageAssets } from '../packages/detector-yamnet/stage-assets.mjs';

const source = path.resolve('apps/extension');
const flags = process.argv.slice(2);
const previews = {
  '--r5-preview':{dir:'r5-preview',version:'0.5.0.1',name:'candidate B',
    plugin:async () => (await import('./eval/r5-candidate.mjs')).candidateBPlugin()},
  '--r5-preview-c':{dir:'r5-preview-c',version:'0.5.0.2',name:'candidate C',
    plugin:async () => (await import('./eval/r5-candidate-c.mjs')).candidateCPlugin()},
  '--fast-preview':{dir:'fast-preview',version:'0.7.0.1',name:'Fast Sound Controls preview',
    plugin:async () => (await import('./eval/r5-candidate-c.mjs')).candidateCPlugin()},
  '--component-preview':{dir:'component-preview',version:'0.8.2.4',name:'Selected Components hybrid preview'},
  '--selective-gunshot':{dir:'selective-gunshot',version:'0.6.0.3',name:'Selective Gunshot preview 3'}
};
const preview = previews[flags[0]];
const selective = flags[0] === '--selective-gunshot';
const fast = flags[0] === '--fast-preview';
const component = flags[0] === '--component-preview';
// Some catalog modules build maps at import time. Legacy builds drop the labeled
// fast call sites and their entire dependency trees, including map construction.
const omitFastImports = {
  name:'omit-fast-imports',
  setup(builder) {
    builder.onResolve({filter:/^(?:\.\.\/|\.\/)(?:fast|extra-sounds)\//}, args =>
      ({path:path.resolve(args.resolveDir, args.path + '.ts'), sideEffects:false}));
  }
};
if (flags.length && (flags.length !== 1 || !preview)) throw Error('Unknown build option');
const output = path.resolve('dist',preview?.dir ?? '');
await mkdir(output, {recursive:true});
const staging = await mkdtemp(path.join(output,'.build-'));
const unpacked = path.join(output,'extension');
const archive = path.join(output,'selective-hush.zip');
async function clean(dir) {
  if (path.dirname(dir) !== output) throw new Error('Invalid build path');
  await rm(dir,{recursive:true,force:true});
}
async function collect(folder, prefix='') {
  const files = {};
  for (const item of await readdir(folder,{withFileTypes:true})) {
    const name=prefix+item.name, location=path.join(folder,item.name);
    if (item.isDirectory()) Object.assign(files, await collect(location,name+'/'));
    else files[name]=new Uint8Array(await readFile(location));
  }
  return files;
}
try {
  const result = await build({
    metafile:selective || component,
    dropLabels:fast ? [] : ['FAST_PREVIEW'],
    plugins:[...(preview?.plugin ? [await preview.plugin()] : []), ...(fast ? [] : [omitFastImports])],
    entryPoints:component ? {
      sw:path.join(source,'src/component/sw.ts'), offscreen:path.join(source,'src/component/offscreen.ts'),
      popup:path.join(source,'src/component/popup.ts'), overlay:path.join(source,'src/overlay.ts'),
      components:path.join(source,'src/component/worklet.ts'),
      'exact-worker':path.join(source,'src/component/exact-worker.ts'),
      'reference-editor':path.join(source,'src/component-reference/editor.ts')
    } : selective ? {
      sw:path.join(source,'src/selective/sw.ts'),offscreen:path.join(source,'src/selective/offscreen.ts'),
      popup:path.join(source,'src/selective/popup.ts'),overlay:path.join(source,'src/overlay.ts'),
      'selective-gunshot':path.join(source,'src/worklet/selective-gunshot.ts')
    } : {
      sw:path.join(source,'src/sw.ts'),offscreen:path.join(source,'src/offscreen.ts'),
      tap:path.join(source,'src/worklet/tap.ts'),popup:path.join(source,'src/popup/index.ts'),
      ...(fast ? {'fast-peak':path.join(source,'src/worklet/fast-peak.ts')} : {}),
      overlay:path.join(source,'src/overlay.ts'),
      'detector-worker':path.resolve('packages/detector-yamnet/src/worker.ts')
    },bundle:true,outdir:staging,platform:'browser',format:'iife',target:'chrome127',legalComments:'eof'
  });
  for (const asset of ['manifest.json','popup.html','offscreen.html','popup.css','_locales','icons']) {
    await cp(path.join(source,asset),path.join(staging,asset),{recursive:true});
  }
  if (preview) {
    const file = path.join(staging,'manifest.json');
    const manifest = JSON.parse(await readFile(file,'utf8'));
    Object.assign(manifest,component ? {name:'__MSG_componentName__',version:preview.version,version_name:preview.name}
      : selective ? {name:'__MSG_selectiveName__',version:preview.version,version_name:preview.name}
      : fast ? {name:'__MSG_fastName__',version:preview.version,version_name:preview.name}
      : {name:'Selective Hush (r5 preview)',version:preview.version,version_name:'r5 preview ('+preview.name+')'});
    if (selective || component) {
      delete manifest.commands;
      manifest.content_security_policy.extension_pages = "script-src 'self'; object-src 'none'; connect-src 'none'";
    }
    await writeFile(file,JSON.stringify(manifest,null,2)+'\n');
  }
  if (component) {
    for (const [outputName, output] of Object.entries(result.metafile.outputs)) {
      const testInput = Object.entries(output.inputs).find(([input, use]) =>
        use.bytesInOutput > 0 && /(?:^|[\\/])(?:work|eval|fixtures|tests?)(?:[\\/]|$)/.test(input));
      if (testInput) throw new Error('Evaluation input in ' + outputName + ': ' + testInput[0]);
    }
    const modules = Object.entries(result.metafile.outputs).flatMap(([outputName, output]) =>
      Object.entries(output.inputs)
        .filter(([input, use]) => /component-mask-v\d+\.json$/.test(input) && use.bytesInOutput > 0)
        .map(([input]) => ({file:path.basename(outputName), weights:input})));
    if (modules.length !== 1 || modules[0].file !== 'components.js' ||
        path.basename(modules[0].weights) !== 'component-mask-v3.json') {
      throw new Error('Expected the component model only in the audio worklet');
    }
    const notice = path.resolve('packages/engine/assets/COMPONENT-MASK-NOTICE.txt');
    const hash = createHash('sha256').update(await readFile(modules[0].weights)).digest('hex');
    if (!(await readFile(notice, 'utf8')).includes(hash)) throw new Error('Component model or notice hash mismatch');
    await mkdir(path.join(staging, 'assets'), {recursive:true});
    await cp(notice, path.join(staging, 'assets/COMPONENT-MASK-NOTICE.txt'));
    for (const html of ['popup.html','reference-editor.html']) {
      const contents = await readFile(path.join(source,'component',html),'utf8');
      await writeFile(path.join(staging,html),contents.replaceAll('\r\n','\n'));
    }
    const css = await Promise.all(['popup.css','component/popup.css'].map(p=>readFile(path.join(source,p),'utf8')));
    await writeFile(path.join(staging,'popup.css'), css.join('\n').replaceAll('\r\n','\n'));
  } else if (selective) {
    const modelOutputs = Object.entries(result.metafile.outputs).flatMap(([name,record]) =>
      Object.entries(record.inputs).filter(([dependency,usage]) =>
        /gunshot-mask-v\d+\.json$/.test(dependency) && usage.bytesInOutput > 0
      ).map(([dependency]) => ({file:path.basename(name),dependency})));
    if (modelOutputs.length !== 1 || modelOutputs[0].file !== 'selective-gunshot.js') {
      throw new Error('Expected exactly one packaged model, in the audio worklet');
    }
    const notice = path.resolve('packages/engine/assets/GUNSHOT-MASK-NOTICE.txt');
    const modelHash = createHash('sha256').update(await readFile(modelOutputs[0].dependency)).digest('hex');
    if (!(await readFile(notice,'utf8')).includes('Model JSON SHA-256: '+modelHash)) {
      throw new Error('Bundled gunshot model differs from its credit notice');
    }
    await mkdir(path.join(staging,'assets'),{recursive:true});
    await cp(notice,path.join(staging,'assets/GUNSHOT-MASK-NOTICE.txt'));
    await cp(path.join(source,'selective/popup.html'),path.join(staging,'popup.html'));
    const css = await Promise.all(['popup.css','selective/popup.css'].map(p=>readFile(path.join(source,p),'utf8')));
    await writeFile(path.join(staging,'popup.css'),css.join('\n'));
  } else await stageAssets(staging);
  if (fast) {
    const html = await readFile(path.join(staging,'popup.html'),'utf8');
    const panel = await readFile(path.join(source,'fast/panel.html'),'utf8');
    const anchor = '<section class="session"';
    if (!html.includes(anchor) || !html.includes('</details>')) throw new Error('Missing fast controls anchor');
    await writeFile(path.join(staging,'popup.html'),html.replace(anchor,panel.trim().replaceAll('\r\n','\n')+'\n'+anchor)
      .replace('</details>', '<section id="extra-sounds"></section></details>'));
    const css = await readFile(path.join(staging,'popup.css'),'utf8');
    const extraCss = await readFile(path.join(source,'fast/popup.css'),'utf8');
    await writeFile(path.join(staging,'popup.css'),css+'\n'+extraCss.replaceAll('\r\n','\n'));
  }
  if (selective || fast || component) {
    const variant = component ? 'component' : fast ? 'fast' : 'selective';
    for (const lang of ['ko','en']) {
      const rel=path.join('_locales',lang,'messages.json'), dst=path.join(staging,rel);
      const merged={...JSON.parse(await readFile(dst,'utf8')),
        ...JSON.parse(await readFile(path.join(source,variant,rel),'utf8'))};
      await writeFile(dst,JSON.stringify(merged,null,2)+'\n');
    }
  }
  const files=await collect(staging);
  if (Object.keys(files).some(f=>/fixtures|\.wav$/i.test(f))) throw new Error('Fixture in package');
  const zipped=zipSync(files,{level:6,mtime:new Date(2020,0,1)});
  await writeFile(archive+'.tmp',zipped);
  await clean(unpacked);
  await rename(staging,unpacked);
  await rename(archive+'.tmp',archive);
  console.log('Built',Object.keys(files).length,'files;',zipped.length,'bytes in',archive);
} finally { await clean(staging); }

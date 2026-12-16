import { build } from 'esbuild'
import { copyFile, mkdir, readFile, writeFile } from 'node:fs/promises'
const outdir = '../wwwroot'
await mkdir(outdir, { recursive: true })
await copyFile('index.html', outdir + '/index.html')
let notices = ''
for (const dep of ['monaco-editor', 'lucide', '@xterm/xterm', '@xterm/addon-fit']) {
  notices += '\n\n' + dep + '\n' + (await readFile('node_modules/' + dep + '/LICENSE', 'utf8'))
}
notices += '\n\n' + (await readFile('node_modules/monaco-editor/ThirdPartyNotices.txt', 'utf8'))
await writeFile(outdir + '/THIRD-PARTY-NOTICES.txt', notices)
const base = {
  outdir,
  bundle: true,
  metafile: true,
  minify: true,
  legalComments: 'eof',
  target: 'edge119',
  loader: { '.ttf': 'file', '.svg': 'dataurl' },
}
const worker = await build({
  ...base,
  entryPoints: { worker: './node_modules/monaco-editor/esm/vs/editor/editor.worker.js' },
})
const app = await build({ ...base, entryPoints: ['main.js'], splitting: true, format: 'esm' })
// Only include chunks from this build in the desktop distribution.
const assets = [...Object.keys(worker.metafile.outputs), ...Object.keys(app.metafile.outputs)]
await writeFile(outdir + '/assets.txt', assets.map((path) => path.slice(3)).join('\n'))

import * as monaco from 'monaco-editor/editor/editor.main.js'
import { Terminal } from '@xterm/xterm'
import { FitAddon } from '@xterm/addon-fit'
self.MonacoEnvironment = { getWorker: () => new Worker('worker.js') }
export function settingsEditor(target, text, original, section, changed) {
  monaco.editor.setTheme(document.documentElement.classList.contains('light') ? 'vs' : 'vs-dark')
  if (!monaco.languages.getLanguages().some((l) => l.id === 'toml')) {
    monaco.languages.register({ id: 'toml' })
    monaco.languages.setMonarchTokensProvider('toml', {
      tokenizer: {
        root: [
          [/#.*$/, 'comment'],
          [/^\s*\[.*?\]/, 'type'],
          [/[\w.-]+(?=\s*=)/, 'key'],
          [/"(?:[^"\\]|\\.)*"|'[^']*'/, 'string'],
          [/\b(true|false)\b/, 'keyword'],
          [/\b\d+\b/, 'number'],
        ],
      },
    })
  }
  const opts = {
    automaticLayout: true,
    minimap: { enabled: false },
    scrollBeyondLastLine: false,
    fontSize: 13,
    wordWrap: 'on',
    padding: { top: 12 },
    lineNumbersMinChars: 3,
    contextmenu: false,
  }
  const language = section === 'workflow' ? 'markdown' : 'toml'
  const model = monaco.editor.createModel(text, language)
  const before = original == null ? null : monaco.editor.createModel(original, language)
  const editor = before
    ? monaco.editor.createDiffEditor(target, { ...opts, readOnly: true })
    : monaco.editor.create(target, { ...opts, model })
  if (before) editor.setModel({ original: before, modified: model })
  else model.onDidChangeContent(changed)
  return {
    value: () => model.getValue(),
    dispose() {
      editor.dispose()
      model.dispose()
      before?.dispose()
    },
  }
}
export function create({ $, rpc, escape, btn, ico, toast, fail }) {
  let id,
    editing = false,
    widget,
    diff,
    model,
    selected,
    activeTree = '',
    terminal,
    fit
  const files = new Map(),
    buffers = new Map()
  const opts = {
    automaticLayout: true,
    readOnly: true,
    minimap: { enabled: false },
    scrollBeyondLastLine: false,
    fontSize: 13,
    fontFamily: 'Cascadia Mono,Consolas,monospace',
    lineNumbersMinChars: 3,
    padding: { top: 12 },
    contextmenu: true,
  }
  function theme(dark) {
    monaco.editor.setTheme(dark ? 'vs-dark' : 'vs')
  }
  function dirty() {
    rpc('dirty', { key: id, value: [...files.values()].some((f) => f.dirty) }).catch(fail)
  }
  function tabs() {
    $('tabs').innerHTML =
      [...files]
        .map(
          ([path, f]) =>
            `<div class="${selected === path ? 'active' : ''}">${btn('tab', (f.dirty ? '● ' : '') + (f.diff ? 'Δ ' : '') + path.split('/').pop(), '', 'plain', path, path)}${btn('closeFile', '', 'X', 'plain', path, '關閉分頁')}</div>`,
        )
        .join('') + btn('treeRefresh', '', 'RefreshCw', 'plain small', '', '更新檔案樹')
  }
  function show(path) {
    selected = path
    tabs()
    const f = files.get(path)
    $('fallback').hidden = !!f
    $('editor').hidden = !f
    if (!f) return
    if (diff !== f.diff || !widget) {
      widget?.dispose()
      $('editor').replaceChildren()
      diff = f.diff
      widget = diff
        ? monaco.editor.createDiffEditor($('editor'), {
            ...opts,
            renderSideBySide: true,
            useInlineViewWhenSpaceIsLimited: true,
          })
        : monaco.editor.create($('editor'), { ...opts, model: null, readOnly: !editing })
    }
    model = f.after
    widget.setModel(diff ? { original: f.before, modified: f.after } : model)
    widget.layout()
  }
  function close(path) {
    const f = files.get(path)
    if (!f) return
    if (f.dirty && !confirm('放棄尚未儲存的變更？')) return
    if (selected === path) widget?.setModel(null)
    f.after.dispose()
    f.before?.dispose()
    files.delete(path)
    show(path === selected ? [...files.keys()].pop() : selected)
    dirty()
  }
  async function open(path, isDiff = false) {
    const name = (isDiff ? 'Δ/' : '') + path,
      task = id
    if (files.has(name)) return show(name)
    const data = await rpc(isDiff ? 'diff' : 'read', { file: path })
    if (task !== id || files.has(name)) return
    const language =
      monaco.languages.getLanguages().find((l) => l.extensions?.includes('.' + path.split('.').pop().toLowerCase()))
        ?.id || 'plaintext'
    const entry = {
      path,
      diff: isDiff,
      dirty: false,
      version: data.version,
      after: monaco.editor.createModel(isDiff ? data.after : data.text, language),
    }
    if (isDiff) entry.before = monaco.editor.createModel(data.before, language)
    else
      entry.after.onDidChangeContent(() => {
        entry.dirty = true
        tabs()
        dirty()
      })
    files.set(name, entry)
    show(name)
  }
  async function save() {
    const f = files.get(selected)
    if (!editing || !f || diff) return
    const text = model.getValue()
    f.version = await rpc('save', { text, file: selected, version: f.version })
    f.dirty = f.after.getValue() !== text
    dirty()
    tabs()
    toast('已儲存 ' + f.path)
  }
  async function tree(parent, file = '') {
    const task = id,
      items = await rpc('files', { file })
    if (task !== id) return
    parent.innerHTML = items
      .map((i) =>
        i.dir
          ? `<details><summary data-path="${escape(i.file)}">${ico('Folder', 14)}${escape(i.name)}</summary><div></div></details>`
          : btn('file', i.name, 'File', 'file', i.file, i.file),
      )
      .join('')
    for (const details of parent.querySelectorAll('details'))
      details.ontoggle = () => {
        if (details.open) tree(details.lastElementChild, details.firstElementChild.dataset.path)
      }
  }
  function refreshTree() {
    if (!id) return
    $('files').innerHTML =
      `<div class="between">檔案總管 ${editing ? btn('create', '', 'FilePlus2', 'plain small', '', '新增檔案') : ''}</div><div id="tree"></div>`
    tree($('tree')).catch(fail)
  }
  function clear() {
    widget?.dispose()
    widget = null
    model = null
    selected = null
    files.forEach((f) => {
      f.after.dispose()
      f.before?.dispose()
    })
    files.clear()
    terminal?.dispose()
    terminal = null
    $('terminal').replaceChildren()
    $('terminal').hidden = true
    $('editor').replaceChildren()
    $('tabs').replaceChildren()
    $('files').replaceChildren()
    id = ''
    activeTree = ''
  }
  function sync(job, detail) {
    const edit = job.phase === 'Editing'
    const stamp = job.key + ':' + edit + ':' + (detail.review?.sha || '')
    if (job.key !== id) {
      clear()
      id = job.key
    }
    if (activeTree !== stamp) {
      if (activeTree && !editing) {
        for (const p of [...files.keys()]) close(p)
      }
      editing = edit
      activeTree = stamp
      if (widget && !diff) widget.updateOptions({ readOnly: !edit })
      refreshTree()
      tabs()
    }
    const review = job.phase === 'Review' && detail.review
    $('tools').innerHTML =
      `${editing ? btn('save', '儲存', 'Save', 'small') + btn('rename', '重新命名', '', 'plain small') : ''}
    ${review ? btn('changes', '變更 ' + review.files.length, 'FileDiff', 'small') : ''}
    ${btn('folder', '', 'FolderOpen', 'plain small', id, '工作目錄')}<div class="grow"></div>
    ${job.terminal ? btn('closeTerm', '關閉終端', 'X', 'small') : edit ? btn('terminal', '終端', 'Terminal', 'small') : '<small>唯讀</small>'}`
    $('fallback').innerHTML =
      `<div class="stack"><div><small>${escape(job.path)} #${job.iid}</small><h2>${escape(job.title)}</h2></div>
    <p class="wrap">${escape(job.note)}</p>
    ${
      review
        ? `<div class="between"><h3>變更檔案 · ${review.files.length}</h3>${btn('preview', '發佈摘要', 'GitPullRequest', 'primary small')}</div><div class="mono">${review.sha}</div>
     <div>${review.files.map((f) => `<button class="plain" style="width:100%;justify-content:start" data-act="diff" data-val="${escape(f.path)}"><b class="good">${f.type}</b><span class="trim">${escape(f.path)}</span></button>`).join('')}</div>
     <div class="wrap">${escape(detail.testSummary)}</div>`
        : `<div class="wrap">${escape(detail.description || '正在讀取 Issue…')}</div>`
    }</div>`
    if (!selected) show(undefined)
    if (job.terminal && !terminal) mountTerm()
  }
  function mountTerm() {
    $('terminal').hidden = false
    terminal = new Terminal({
      cursorBlink: true,
      fontSize: 13,
      fontFamily: 'Cascadia Mono,Consolas,monospace',
      theme: { background: '#12151d' },
    })
    fit = new FitAddon()
    terminal.loadAddon(fit)
    terminal.open($('terminal'))
    terminal.onData((text) => rpc('input', { text, key: id }).catch(fail))
    terminal.onResize(({ cols, rows }) => rpc('resize', { cols, rows, key: id }).catch(fail))
    fit.fit()
    terminal.write(buffers.get(id) || '')
    terminal.focus()
  }
  new ResizeObserver(() => {
    if (terminal && $('terminal').clientWidth) fit.fit()
  }).observe($('terminal'))
  function termEvent(e) {
    if (e.type === 'terminal') {
      buffers.set(e.key, ((buffers.get(e.key) || '') + e.text).slice(-180000))
      if (e.key === id) terminal?.write(e.text)
    } else {
      buffers.delete(e.key)
      if (id === e.key) {
        terminal?.dispose()
        terminal = null
        $('terminal').replaceChildren()
        $('terminal').hidden = true
      }
    }
  }
  async function action(op, v) {
    if (op === 'file') await open(v)
    if (op === 'diff') await open(v, true)
    if (op === 'save') await save()
    if (op === 'treeRefresh') refreshTree()
    if (op === 'changes') show(undefined)
    if (op === 'tab') show(v)
    if (op === 'closeFile') close(v)
    if (op === 'create') {
      const file = prompt('新檔案的相對路徑')
      if (file) {
        await rpc('create', { file })
        refreshTree()
        await open(file)
      }
    }
    if (op === 'rename' && selected && !diff) {
      const to = prompt('重新命名為', selected)
      if (to && to !== selected) {
        await save()
        await rpc('rename', { file: selected, to })
        close(selected)
        refreshTree()
        await open(to)
      }
    }
  }
  function feedback() {
    if (!widget || !selected) return
    const line = (diff ? widget.getModifiedEditor() : widget).getPosition()?.lineNumber
    $('instruction').value += files.get(selected).path + ' L' + line + ' '
    $('instruction').focus()
  }
  return { sync, clear, theme, termEvent, action, feedback, dirty: () => [...files.values()].some((f) => f.dirty) }
}

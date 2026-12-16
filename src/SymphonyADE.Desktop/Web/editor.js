import * as monaco from 'monaco-editor/editor/editor.main.js'
import { Terminal } from '@xterm/xterm'
import { FitAddon } from '@xterm/addon-fit'
import { gitPanel } from './gitPanel.js'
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
export function create(helpers) {
  const { $, rpc, escape, btn, ico, toast, fail, followChat, terminalButton } = helpers
  let id, job, reviewSha, editing = false, widget, diff, selected, terminal, fit, generation = 0
  const files = new Map(), buffers = new Map()
  const active = () => files.get(selected)
  const git = gitPanel(helpers, active, updateDiff)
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
  const isDirty = () => [...files.values()].some((f) => f.dirty)
  function dirty() {
    rpc('dirty', { key: id, value: isDirty() }).catch(fail)
  }
  function tabs() {
    $('codexTab').setAttribute('aria-selected', String(!selected))
    $('codexTab').tabIndex = selected ? -1 : 0
    $('fileTabs').innerHTML = [...files].map(([name, f]) => {
      const prefix = f.kind === 'review' ? '審查 ' : f.kind === 'working' ? '變更 ' : f.dirty ? '● ' : ''
      const title = prefix + f.path + (f.sha ? ' · ' + f.sha.slice(0, 8) : '')
      return `<div class="fileTab">
        <button role="tab" aria-selected="${name === selected}" tabindex="${name === selected ? 0 : -1}"
          aria-controls="editor" class="plain" data-act="tab" data-val="${escape(name)}" title="${escape(title)}">
          ${ico(f.before ? 'FileDiff' : 'File', 14)}<span class="trim">${escape(prefix + f.path.split('/').pop())}</span>
        </button>${btn('closeFile', '', 'X', 'plain', name, '關閉 ' + title)}</div>`
    }).join('')
  }
  function tools() {
    const f = active()
    $('tools').hidden = !f
    if (!f) return
    const label = f.kind === 'working' ? 'HEAD → 工作目錄' :
      f.kind === 'review' ? '審查 · ' + f.sha.slice(0, 8) : editing ? '' : '唯讀'
    $('tools').innerHTML = `<span class="grow trim" title="${escape(f.path)}">${escape(f.path)}</span>
      ${f.kind === 'working' ? `<span id="diffState" class="warn trim" title="${escape(f.status)}">${escape(f.status)}</span>
        ${btn('gitRefresh', '', 'RefreshCw', 'plain small', '', '更新工作中 Diff')}` : ''}
      <small>${label}</small>
      ${f.kind === 'review' ? btn('feedback', '行號回饋', 'MessageSquare', 'small') +
        btn('preview', '發佈', 'GitPullRequest', 'small') : ''}
      ${editing && !f.before ? btn('save', '儲存', 'Save', 'small') + btn('rename', '重新命名', '', 'plain small') : ''}
      ${editing ? terminalButton(job) + btn('capture', '建立審查', 'FileDiff', 'small') : ''}`
  }
  function show(name) {
    const f = files.get(name)
    const previous = active()
    if (previous && previous !== f) previous.view = widget.saveViewState()
    selected = f ? name : undefined
    tabs()
    tools()
    $('chat').hidden = !!f
    $('editor').hidden = !f
    if (!f) {
      widget?.setModel(null)
      followChat()
    } else {
      $('editor').setAttribute('aria-label', f.path)
      if (!widget || diff !== !!f.before) {
        widget?.dispose()
        $('editor').replaceChildren()
        diff = !!f.before
        widget = diff
          ? monaco.editor.createDiffEditor($('editor'), {
              ...opts, renderSideBySide: true, useInlineViewWhenSpaceIsLimited: true,
            })
          : monaco.editor.create($('editor'), { ...opts, model: null, readOnly: !editing })
      }
      if (previous !== f) {
        widget.setModel(diff ? { original: f.before, modified: f.after } : f.after)
        if (f.view) widget.restoreViewState(f.view)
      }
      widget.layout()
      $('fileTabs').querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    }
    git.visibility()
  }
  function disposeFile(f) {
    f.after.dispose()
    f.before?.dispose()
  }
  function close(name) {
    const f = files.get(name)
    if (!f || (f.dirty && !confirm('放棄尚未儲存的變更？'))) return
    files.delete(name)
    if (selected === name) show([...files.keys()].pop())
    else tabs()
    disposeFile(f)
    if (f.dirty) dirty()
  }
  async function open(path, kind = 'file') {
    const sha = kind === 'review' ? reviewSha : undefined
    if (kind === 'review' && !sha) return
    const name = JSON.stringify([kind, path, sha])
    if (files.has(name)) return show(name)
    const stamp = generation
    const data = kind === 'working' ? { before: '', after: '' } :
      await rpc(sha ? 'diff' : 'read', { key: id, file: path, sha })
    if (stamp !== generation || (sha && sha !== reviewSha) || files.has(name)) return
    const language = monaco.languages.getLanguages().find((l) =>
      l.extensions?.includes('.' + path.split('.').pop().toLowerCase()))?.id || 'plaintext'
    const entry = {
      path, kind, sha, dirty: false, version: data.version,
      status: kind === 'working' ? '讀取中…' : '',
      after: monaco.editor.createModel(kind === 'file' ? data.text : data.after, language),
    }
    if (kind !== 'file') entry.before = monaco.editor.createModel(data.before, language)
    else entry.after.onDidChangeContent((event) => {
      if (entry.dirty || event.isFlush) return
      entry.dirty = true
      tabs()
      dirty()
    })
    files.set(name, entry)
    show(name)
  }
  async function reloadForEditing(f) {
    const data = await rpc('read', { key: id, file: f.path })
    if (!editing || f.after.isDisposed() || f.dirty || f.version === data.version) return
    const view = active() === f && widget.saveViewState()
    f.version = data.version
    f.after.setValue(data.text)
    if (view) widget.restoreViewState(view)
  }
  function updateDiff(f, data, error = '') {
    if (active() !== f) return
    f.status = error
    $('diffState').textContent = $('diffState').title = error
    if (!data) return
    for (const part of ['before', 'after']) {
      if (f[part].getValue() === data[part]) continue
      const view = widget.saveViewState()
      f[part].setValue(data[part])
      widget.restoreViewState(view)
    }
  }
  async function save() {
    const f = active()
    if (!editing || !f || f.before || !f.dirty) return
    const text = f.after.getValue()
    f.version = await rpc('save', { key: id, text, file: f.path, version: f.version })
    if (f.after.isDisposed()) return
    f.dirty = f.after.getValue() !== text
    dirty()
    tabs()
    git.visibility(true)
    toast('已儲存 ' + f.path)
  }
  async function tree(parent, file = '') {
    const items = await rpc('files', { key: id, file })
    if (!parent.isConnected) return
    parent.innerHTML = items.map((i) => i.dir
      ? `<details><summary data-path="${escape(i.file)}" title="${escape(i.file)}">${ico('ChevronRight', 12)}${ico('Folder', 15)}<span class="trim">${escape(i.name)}</span></summary><div></div></details>`
      : btn('file', i.name, 'File', 'file', i.file, i.file)).join('')
    for (const details of parent.querySelectorAll('details'))
      details.ontoggle = () => {
        if (details.open) tree(details.lastElementChild, details.firstElementChild.dataset.path).catch(fail)
      }
  }
  function refreshTree() {
    if (!id) return
    $('files').innerHTML = `<div class="between paneTitle">檔案總管<div class="row">
      ${editing ? btn('create', '', 'FilePlus2', 'plain small', '', '新增檔案') : ''}
      ${btn('folder', '', 'FolderOpen', 'plain small', id, '開啟工作目錄')}
      ${btn('treeRefresh', '', 'RefreshCw', 'plain small', '', '更新檔案樹')}</div></div><div id="tree"></div>`
    if (job.eligible) tree($('tree')).catch(fail)
    else $('tree').textContent = '請重新同步後查看工作目錄。'
  }
  function clear(workspace = false) {
    generation++
    git.clear()
    widget?.dispose()
    widget = null
    selected = undefined
    files.forEach(disposeFile)
    files.clear()
    terminal?.dispose()
    terminal = null
    if (workspace) buffers.clear()
    $('terminal').replaceChildren()
    $('terminal').hidden = true
    $('editor').replaceChildren()
    $('files').replaceChildren()
    id = job = reviewSha = undefined
    editing = false
    show()
  }
  function sync(next, detail) {
    const first = !id
    const edit = next.phase === 'Editing' && next.eligible
    const takingOver = edit && !editing
    const sha = next.phase === 'Review' ? detail.review?.sha : undefined
    const refresh = first || editing !== edit || job.eligible !== next.eligible || reviewSha !== sha
    id = next.key
    job = next
    editing = edit
    reviewSha = sha
    if (refresh) {
      for (const [name, f] of files) {
        if (f.sha && f.sha !== sha) close(name)
        // Codex may have changed files opened in read-only mode before handover.
        if (takingOver && f.kind === 'file' && !f.dirty) reloadForEditing(f).catch(fail)
      }
      if (widget && !diff) widget.updateOptions({ readOnly: !editing })
      refreshTree()
    }
    tools()
    git.sync(job, detail)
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
    const stamp = generation
    if (op === 'file') await open(v)
    if (op === 'diff') await open(v, 'review')
    if (op === 'working') await open(v, 'working')
    if (op === 'gitRefresh') git.visibility(true)
    if (op === 'save') await save()
    if (op === 'treeRefresh') refreshTree()
    if (op === 'codex') show()
    if (op === 'tab') show(v)
    if (op === 'closeFile') close(v)
    if (op === 'create') {
      const file = prompt('新檔案的相對路徑')
      if (file) {
        await rpc('create', { key: id, file })
        if (stamp !== generation) return
        refreshTree()
        git.visibility(true)
        await open(file)
      }
    }
    if (op === 'rename' && editing && selected && !diff) {
      const name = selected, file = active().path
      const to = prompt('重新命名為', file)
      if (to && to !== file) {
        await save()
        if (stamp !== generation || name !== selected || active().dirty) return
        await rpc('rename', { key: id, file, to })
        if (stamp !== generation) return
        close(name)
        refreshTree()
        git.visibility(true)
        await open(to)
      }
    }
  }
  function feedback() {
    if (active()?.kind !== 'review') return
    const line = widget.getModifiedEditor().getPosition()?.lineNumber ?? 1
    const input = $('instruction')
    if (input.value && !input.value.endsWith('\n')) input.value += '\n'
    input.value += active().path + ' L' + line + ' '
    show()
    input.focus()
  }
  return { sync, clear, theme, termEvent, action, feedback, dirty: isDirty, visibility: git.visibility }
}

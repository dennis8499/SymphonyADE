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
  const editable = (f) => editing && f?.kind === 'file' && !f.loading && f.format?.supported &&
    (!f.format.needsConfirmation || f.confirmed)
  const canSave = (f) => editable(f) || job?.phase === 'Ineligible' && f?.dirty && f.kind === 'file' &&
    !f.loading && f.format?.supported && (!f.format.needsConfirmation || f.confirmed)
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
  function encodings(format, side = '') {
    if (!format) return ''
    const eol = format.eol === '無' ? '無換行' : format.eol === '混合' ? '混合換行' : format.eol
    const label = format.label + (format.supported ? ' · ' + eol : '')
    if (format.bom || format.name === '檔案過大') return `<small>${escape(label)}</small>`
    return `<select class="encoding" data-side="${side}" aria-label="${side === 'before' ? '原始' : side ? '變更後' : '檔案'}編碼"
        title="${escape(label)} · 使用其他編碼重新開啟">
      <option value="" selected disabled>${escape(label)}</option>
      <optgroup label="使用其他編碼重新開啟">
        <option value="auto">依專案偏好</option>
        ${['UTF-8', 'Big5', 'UTF-16 LE', 'UTF-16 BE'].map((s) => `<option>${s}</option>`).join('')}
      </optgroup></select>`
  }
  function tools() {
    const f = active()
    $('tools').hidden = !f
    if (!f) return
    const label = f.kind === 'working' ? 'HEAD → 工作目錄' :
      f.kind === 'review' ? '審查 · ' + f.sha.slice(0, 8) : editable(f) ? '' : canSave(f) ? '唯讀 · 僅可保存' : '唯讀'
    if (!f.before && !diff) widget?.updateOptions({ readOnly: !editable(f) })
    $('tools').innerHTML = `<span class="grow trim" title="${escape(f.path)}">${escape(f.path)}</span>
      ${f.kind === 'working' ? `<span id="diffState" class="warn trim" title="${escape(f.status)}">${escape(f.status)}</span>
        ${btn('gitRefresh', '', 'RefreshCw', 'plain small', '', '更新工作中 Diff')}` : ''}
      <small>${label}</small>
      ${f.before ? encodings(f.beforeFormat, 'before') +
        (f.beforeFormat && f.afterFormat ? '<small>→</small>' : '') + encodings(f.afterFormat, 'after') : encodings(f.format)}
      ${editing && f.format?.needsConfirmation && !f.confirmed ? btn('confirmBig5', '確認 Big5', '', 'small') : ''}
      ${f.kind === 'review' ? btn('feedback', '行號回饋', 'MessageSquare', 'small') +
        (job?.eligible ? btn('preview', '發佈', 'GitPullRequest', 'small') : '') : ''}
      ${canSave(f) ? btn('save', '儲存', 'Save', 'small') : ''}
      ${editable(f) ? `<select id="convert" aria-label="轉換編碼並儲存"><option value="" selected disabled>轉檔</option>
          <option value="UTF-8">轉為 UTF-8 儲存</option><option value="UTF-8 BOM">轉為 UTF-8 BOM 儲存</option></select>` +
        btn('rename', '重新命名', '', 'plain small') : ''}
      ${editing ? terminalButton(job) + btn('capture', '建立審查', 'FileDiff', 'small') : ''}`
  }
  $('tools').onchange = (event) => {
    const el = event.target, value = el.value
    el.selectedIndex = 0
    if (el.id === 'convert') {
      if (confirm(`將 ${active().path} 轉為 ${value} 並寫入目前內容？`)) save(value).catch(fail)
    } else if (el.matches('.encoding')) reopen(active(), el.dataset.side, value === 'auto' ? '' : value).catch(fail)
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
          : monaco.editor.create($('editor'), { ...opts, model: null, readOnly: !editable(f) })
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
    if (!f || f.saving || (f.dirty && !confirm('放棄尚未儲存的變更？'))) return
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
      path, kind, sha, dirty: false, version: data.version, format: data.format,
      beforeFormat: data.beforeFormat, afterFormat: data.afterFormat,
      status: kind === 'working' ? '讀取中…' : '',
      after: monaco.editor.createModel(kind === 'file' ? data.text : data.after, language),
    }
    if (kind !== 'file') entry.before = monaco.editor.createModel(data.before, language)
    else {
      entry.originalLines = entry.after.getLineCount()
      entry.after.onDidChangeContent((event) => {
        if (entry.dirty || event.isFlush) return
        entry.dirty = true
        tabs()
        dirty()
      })
    }
    files.set(name, entry)
    show(name)
  }
  async function reopen(f, side, encoding) {
    if (f.dirty || f.saving) throw new Error('請先儲存變更，或關閉檔案後再重新選擇編碼。')
    if (f.before) {
      const field = side === 'before' ? 'originalEncoding' : 'modifiedEncoding'
      if (f.kind === 'working') {
        f[field] = encoding
        return git.visibility(true)
      }
      if (f.loading) return
      f.loading = true
      try {
        const data = await rpc('diff', { key: id, file: f.path, sha: f.sha,
          originalEncoding: f.originalEncoding, modifiedEncoding: f.modifiedEncoding, [field]: encoding })
        if (f.after.isDisposed()) return
        f[field] = encoding
        f.before.setValue(data.before)
        f.after.setValue(data.after)
        f.beforeFormat = data.beforeFormat
        f.afterFormat = data.afterFormat
        if (active() === f) tools()
      } finally { f.loading = false }
      return
    }
    const request = f.loading = Symbol()
    if (active() === f) tools()
    try {
      const data = await rpc('read', { key: id, file: f.path, encoding })
      if (f.loading !== request || f.after.isDisposed() || f.dirty) return
      const view = active() === f && widget.saveViewState()
      f.version = data.version
      f.format = data.format
      f.encoding = encoding
      f.confirmed = false
      f.after.setValue(data.text)
      f.originalLines = f.after.getLineCount()
      if (view) widget.restoreViewState(view)
    } finally {
      if (f.loading === request) f.loading = null
      if (active() === f) tools()
    }
  }
  function updateDiff(f, data, error = '') {
    if (active() !== f) return
    f.status = error
    $('diffState').textContent = $('diffState').title = error
    if (!data) return
    const formats = JSON.stringify([data.beforeFormat, data.afterFormat])
    if (formats !== f.formats) {
      f.formats = formats
      f.beforeFormat = data.beforeFormat
      f.afterFormat = data.afterFormat
      tools()
    }
    for (const part of ['before', 'after']) {
      if (f[part].getValue() === data[part]) continue
      const view = widget.saveViewState()
      f[part].setValue(data[part])
      widget.restoreViewState(view)
    }
  }
  async function save(convert = '') {
    const f = active()
    if (!canSave(f) || f.saving || (!f.dirty && !convert)) return
    const lines = f.after.getLineCount()
    const normalize = f.format.eol === '混合' && f.originalLines !== lines
    if (normalize && !confirm('此檔案含混合換行，行數已變更。確定統一為 CRLF 並儲存？')) return
    const text = f.after.getValue()
    f.saving = true
    try {
      const data = await rpc('save', { key: id, text, file: f.path, version: f.version,
        source: f.format.name, encoding: f.encoding, confirmed: f.confirmed, convert, normalize })
      f.version = data.version
      f.originalLines = lines
      f.format = data.format
      f.encoding = data.format.name
    } finally { f.saving = false }
    if (f.after.isDisposed()) return
    f.dirty = f.after.getValue() !== text
    dirty()
    tabs()
    if (active() === f) tools()
    if (job.eligible) git.visibility(true)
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
      ${editing ? btn('exportTemplate', '', 'Layers', 'plain small', '', '從範本寫入專案') : ''}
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
    const preferenceChanged = !first && job.big5First !== next.big5First
    const refresh = first || editing !== edit || job.eligible !== next.eligible || reviewSha !== sha || preferenceChanged
    id = next.key
    job = next
    editing = edit
    reviewSha = sha
    if (refresh) {
      for (const [name, f] of files) {
        if (f.sha && (f.sha !== sha || preferenceChanged)) close(name)
        // Codex may have changed files opened in read-only mode before handover.
        if ((takingOver || preferenceChanged) && f.kind === 'file' && !f.dirty)
          reopen(f, '', preferenceChanged ? '' : f.encoding).catch(fail)
      }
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
    if (op === 'confirmBig5' && active()?.format?.needsConfirmation) {
      active().confirmed = true
      tools()
    }
    if (op === 'treeRefresh') refreshTree()
    if (op === 'templateWritten') {
      for (const [name, file] of files) {
        if (file.path.toLowerCase() === v.toLowerCase() && file.kind === 'file' && !file.dirty) close(name)
      }
      refreshTree()
      git.visibility(true)
      await open(v)
    }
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

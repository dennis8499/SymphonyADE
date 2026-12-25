import './preferences.css'
import { templateStudio } from './templates.js'

const childAgentLimitKey = 'agents.max_concurrent_threads_per_session'
const maxSafeInteger = 9_007_199_254_740_991n

export function normalizePositiveSafeInteger(raw, parsed, badInput = false) {
  if (badInput) return undefined
  if (raw === '') return null
  const match = /^([+-]?)(\d+)(?:\.(\d+))?(?:[eE]([+-]?\d+))?$/.exec(raw)
  if (!match || !Number.isFinite(parsed)) return undefined
  const exponent = Number(match[4] || 0)
  if (!Number.isSafeInteger(exponent) || Math.abs(exponent) > 64 || match[1] === '-') return undefined
  let value = BigInt(match[2] + (match[3] || ''))
  const scale = (match[3]?.length || 0) - exponent
  if (scale > 0) {
    const divisor = 10n ** BigInt(scale)
    if (value % divisor !== 0n) return undefined
    value /= divisor
  } else if (scale < 0) value *= 10n ** BigInt(-scale)
  if (value < 1n || value > maxSafeInteger) return undefined
  const normalized = Number(value)
  return normalized === parsed ? normalized : undefined
}

const tabs = [
  ['general', '一般設定', 'Settings2'],
  ['runtime', 'Codex 執行環境', 'Terminal'],
  ['tools', '工具與擴充', 'Layers'],
  ['workflow', '工作流程', 'Workflow'],
  ['templates', '範本管理', 'Layers'],
  ['advanced', '進階設定', 'CodeXml'],
  ['diagnosis', '環境檢查', 'Activity'],
]
const names = { restricted: '受限', development: '完整開發', custom: '自訂' }
const fallbackEfforts = ['none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'ultra']
const runtime = [
  ['model', '模型', '<span id="modelHint" role="status"></span>'],
  ['model_reasoning_effort', '推理強度', '<span id="effortHint" role="status"></span>'],
  [
    'sandbox_mode',
    '沙箱模式',
    '完整存取可修改其他專案及電腦上的檔案。',
    { 'workspace-write': '工作目錄寫入', 'read-only': '唯讀', 'danger-full-access': '完整存取' },
  ],
  [
    'approval_policy',
    '操作核准',
    '決定命令或檔案操作何時需要核准。',
    { 'on-request': '依需要申請', never: '不提出申請' },
  ],
  ['approvals_reviewer', '核准者', '交由本人或審查 Agent 判斷。', { user: '本人', auto_review: '審查 Agent' }],
  ['sandbox_workspace_write.network_access', '命令連網', '在工作目錄寫入模式中允許下載套件及呼叫網路服務。', true],
  [
    'web_search',
    '網頁搜尋',
    '獨立於終端命令的網路權限。',
    { disabled: '停用', cached: '快取', indexed: '索引', live: '即時搜尋' },
  ],
  ['features.request_permissions_tool', '額外權限申請', '讓 Agent 申請本回合需要的權限。', true],
]
const tools = [
  ['symphony.mcp', 'MCP Servers', '取用已設定的 MCP 服務。自訂服務請至進階設定。', true],
  ['features.plugins', 'Plugins', '允許本機已啟用的外掛。', true],
  ['features.apps', 'Apps', '使用帳號已授權的連接器。', true],
  [
    'symphony.tools_approval',
    '外部工具核准',
    'MCP 和 Apps 可能具有獨立的網路與寫入權限。',
    { inherit: '跟隨本機', writes: '非唯讀需核准', prompt: '每次核准', auto: '自動判斷', approve: '自動同意' },
  ],
  ['features.hooks', 'Codex Hooks', '依 Codex 信任狀態執行，與工作流程腳本分開。', true],
  ['features.multi_agent', '子 Agent', '依明確指示分工，使用額外模型用量。', true],
  ['features.multi_agent_v2', 'Multi-Agent v2', '啟用本機 Codex CLI Multi-Agent V2 的新版子 Agent 功能。', true],
  [childAgentLimitKey, '子 Agent 並行上限', '限制每個 Codex CLI 工作階段的子 Agent thread 數。', null],
]
const hookNames = { after_create: '建立工作目錄後', before_run: '執行前', after_run: '執行後', before_remove: '清理前' }
const get = (o, path) => path.split('.').reduce((a, p) => a?.[p], o)
const present = (v) =>
  v === undefined || v === null ? '跟隨本機' : typeof v === 'object' ? JSON.stringify(v) : String(v)
const blank = { toml: '', workflow: '' }

export function settingsTabs(ico) {
  return `<nav id="prefTabs">${tabs.map(([id, label, icon]) => `<button type="button" data-tab="${id}" class="${id === 'general' ? 'selected' : 'plain'}">${ico(icon)}${label}</button>`).join('')}</nav>
    <div id="preferences" hidden></div>`
}

export function preferences({ $, rpc, esc, ico, state, toast, fail }) {
  const nav = $('prefTabs'),
    panel = $('preferences'),
    form = $('saveSettings')
  let scope = 0,
    page = 'general',
    data,
    templates,
    inspector,
    networkReport,
    previewState,
    encoding,
    inspectError,
    catalog,
    busy = false,
    dirty = false,
    generalDirty = false,
    buffer,
    section = 'toml'
  const scopeName = (id) => state.projects.find((p) => p.id === id)?.path || '專案 ' + id
  const selected = (a, b) => (a === b ? ' selected' : '')
  const option = (v, label, current) => `<option value="${esc(v)}"${selected(v, current)}>${esc(label)}</option>`
  const action = (op, text, icon, cls = '') =>
    `<button type="button" class="${cls}" data-pref="${op}">${icon ? ico(icon) : ''}${text}</button>`
  const request = (action, extra = {}) =>
    rpc(action, { project: scope, draft: data?.draft, original: data?.original, ...extra })
  function mark(value) {
    dirty = value
    if ($('unsaved')) $('unsaved').textContent = dirty ? '尚未儲存' : ''
    if ($('applyPrefs')) $('applyPrefs').disabled = !dirty
    if (nav.isConnected) rpc('configurationDirty', { dirty: dirty || generalDirty }).catch(fail)
  }
  form.addEventListener('input', () => {
    generalDirty = true
    mark(dirty)
  })
  function dispose() {
    templates?.dispose()
    templates = null
    buffer?.dispose()
    buffer = null
  }
  function leave() {
    if (busy || (templates && !templates.canLeave()) || ((dirty || generalDirty) && !confirm('放棄尚未儲存的設定？'))) return false
    generalDirty = false
    mark(false)
    dispose()
    return true
  }
  async function load(extra = {}) {
    const draft = await request('configurationDraft', extra)
    if (!draft) throw new Error('無法讀取設定。')
    if (data?.effective.model_provider !== draft.effective.model_provider) catalog = null
    data = draft
    previewState = null
    mark(JSON.stringify(draft.draft) !== JSON.stringify(draft.original))
  }
  function inherited(key, fromCli, fallback) {
    const parent = data.workspace?.[key]
    const value = parent ?? (fromCli === undefined ? inspector?.local?.[key] : fromCli) ?? fallback
    const source = parent == null ? '跟隨本機' : '繼承工作區'
    return { value, label: value ? source + ' · ' + value : source }
  }
  function inheritedModel() {
    return inherited('model', catalog.localModel, catalog.models.find((m) => m.isDefault)?.model)
  }
  function updateEfforts() {
    const custom = $('customModel')
    const active = (custom.hidden ? data.local.model : custom.value.trim()) || inheritedModel().value
    const model = catalog.models.find((m) => m.model === active)
    const known = model?.efforts?.length > 0
    const choices = known ? model.efforts : fallbackEfforts
    const key = 'model_reasoning_effort'
    const local = data.local[key]
    const parent = inherited(key, catalog.localEffort, model?.defaultEffort)
    const value = local ?? parent.value
    const select = panel.querySelector('[data-option=model_reasoning_effort]')
    select.innerHTML = option('', parent.label, local ?? '') + choices.map((v) => option(v, v, local)).join('')
    if (local != null && !choices.includes(local)) {
      const retained = new Option(local + (known ? '（不支援）' : '（目前值）'), local, true, true)
      retained.disabled = true
      select.add(retained)
    }
    const unsupported = known && value && !choices.includes(value)
    const hint = $('effortHint')
    hint.classList.toggle('warn', Boolean(unsupported))
    hint.textContent = unsupported
      ? `此模型不支援目前的「${value}」，請另選推理強度。`
      : known && model.defaultEffort
        ? '模型預設 · ' + model.defaultEffort
        : '可用強度取決於模型。'
  }
  function updateModels() {
    const { models, loading, error } = catalog
    const local = data.local.model
    const select = panel.querySelector('[data-option=model]')
    const custom = $('customModel')
    const parent = inheritedModel()
    const unlisted = local != null && !models.some((m) => m.model === local)
    select.innerHTML =
      option('', parent.label, local ?? '') +
      models.map((m) => option(m.model, m.displayName || m.model, local)).join('') +
      (loading && unlisted ? option(local, local, local) : '') +
      '<option value="__custom__" data-custom>自訂模型…</option>'
    // A background response must not close the input or replace text being typed.
    const editing = changed || custom.dataset.editing || custom === document.activeElement
    if (!editing && !loading) custom.hidden = !unlisted
    if (!custom.hidden) select.selectedIndex = select.options.length - 1
    select.title = custom.hidden ? local ?? parent.label : '自訂模型 ID'
    panel.querySelector('[data-pref=refreshModels]').disabled = Boolean(loading)
    const hint = $('modelHint')
    hint.classList.toggle('warn', !loading && !models.length)
    hint.title = error || ''
    hint.textContent = loading
      ? '正在讀取本機模型…'
      : !models.length
        ? (error ? '無法讀取模型清單' : '找不到可用模型') + '，請重新整理或自訂模型 ID。'
        : '從本機 Codex 清單選取，或自訂模型 ID。'
    updateEfforts()
  }
  async function refreshModels() {
    const pending = { models: [], ...catalog, loading: true }
    catalog = pending
    updateModels()
    let result
    try {
      result = await request('configurationModels')
    } catch (err) {
      result = { models: [], error: err.message }
    }
    if (catalog !== pending) return
    catalog = result ?? { models: [] }
    if (panel.isConnected && page === 'runtime' && data) updateModels()
  }
  function toolbar() {
    return `<div class="prefBar">
      <label>設定範圍<select id="cfgScope">${option(0, '整個工作區', scope)}${state.cfg.projects.map((p) => option(p.id, scopeName(p.id), scope)).join('')}</select></label>
      <span class="pill ${data.mode === 'restricted' ? 'muted' : 'accent'}">${names[data.mode]}模式</span>
      <div class="grow"></div><small id="unsaved" class="warn">${dirty ? '尚未儲存' : ''}</small>
      ${action('diff', '預覽差異', 'FileDiff', 'small')}${action('check', '檢查設定', 'CircleCheck', 'small')}
      <button type="button" class="primary small" id="applyPrefs" data-pref="save" ${dirty ? '' : 'disabled'}>${ico('Save')} 儲存設定</button>
    </div><div id="prefError" role="alert" hidden></div>`
  }
  const environment = () => previewState || inspector?.environment || state.codex
  function actual(key) {
    const r = environment()
    const profile = data.effective.default_permissions || r?.profile
    if (profile && ['sandbox_mode', 'sandbox_workspace_write.network_access'].includes(key)) return profile
    if (key === 'default_permissions') return profile
    const rule = r?.restrictions?.[key]
    if (rule) return rule
    return get(data.effective, key) ?? get(inspector?.local, key)
  }
  function accountPanel(details = false) {
    const r = environment()
    if (!r) return ''
    const account = r.identity
    const lines = [
      ['登入方式', [account?.method === 'chatgpt' ? 'ChatGPT' : account?.method, account?.email].filter(Boolean).join(' · ')],
      ['方案與工作區', [account?.plan, account?.workspace].filter(Boolean).join(' · ')],
      ['模型供應商', r.provider],
    ]
    if (details) {
      const usage = r.usage
      lines.push(['額度狀態', usage?.reason || (usage?.available === true ? '可用' : '無法取得')])
      if (usage?.balance != null) lines.push(['點數餘額', usage.balance])
      if (usage?.budget) lines.push(['支出與上限', usage.budget])
      for (const w of usage?.windows || []) {
        const period = w.minutes ? `${w.minutes} 分鐘` : ''
        const reset = w.reset ? ' · 重置 ' + new Date(w.reset).toLocaleString('zh-TW') : ''
        lines.push([[w.bucket, period].filter(Boolean).join(' · '), `已用 ${w.used}% · 剩餘 ${Math.round(100 - w.used)}%${reset}`, w.used >= 95 ? 'bad' : w.used >= 80 ? 'warn' : ''])
      }
      for (const [name, value] of Object.entries(inspector?.network || networkReport || {})) lines.push([name, value])
    }
    return `<div class="prefIntro"><h3>Codex 帳號與執行狀態</h3>
      ${action('refreshEnvironment', '重新檢查', 'RefreshCw', 'small')}</div>
      <section class="prefGroup" id="codexReport">
      <div class="prefEntry"><b>${esc(r.version || 'Codex CLI')}</b><span class="${r.canRun ? 'good' : 'warn'}">${esc(r.message)}</span></div>
      ${lines.map(([label,value,tone]) => `<div class="prefEntry"><b>${esc(label)}</b><span class="${tone || ''}">${esc(value || '—')}</span></div>`).join('')}
      </section>`
  }
  function profileEntry() {
    const r = environment()
    const id = data.local.default_permissions
    const profiles = r?.profiles || []
    const parent = data.workspace?.default_permissions || '沿用沙箱或管理預設'
    return `<div class="prefEntry"><div><b>權限設定檔</b><small>選取後由 CLI 決定寫入與連網範圍。請先核對企業政策。</small></div>
      <div><select aria-label="權限設定檔" data-option="default_permissions">
      ${option('', parent, id || '')}
      ${id && !profiles.some(p => p.id === id) ? option(id, id + '（待確認）', id) : ''}
      ${profiles.map(p => `<option value="${esc(p.id)}" ${selected(p.id,id)} ${p.allowed ? '' : 'disabled'}>${esc(p.id)}${p.allowed ? '' : '（受限）'}</option>`).join('')}
      </select><small>${esc(profiles.find(p => p.id === data.effective.default_permissions)?.description || '')}</small></div></div>`
  }
  function entry([key, title, hint, choices]) {
    const local = get(data.local, key),
      effective = get(data.effective, key)
    const origin =
      local !== undefined
        ? scope
          ? '專案'
          : '工作區'
        : get(data.workspace, key) !== undefined
          ? '工作區'
          : effective !== undefined
            ? '受限預設'
            : '本機'
    const value = effective ?? get(inspector?.local, key)
    const model = key === 'model'
    const profileControlled = data.effective.default_permissions && ['sandbox_mode','sandbox_workspace_write.network_access'].includes(key)
    const lock = profileControlled ? '由權限設定檔控制' : environment()?.restrictions?.[key]
    const locked = lock && (profileControlled || environment()?.state !== 'PolicyBlocked')
    const values = choices === true ? { true: '開啟', false: '關閉' } : choices
    const label = values?.[value] ?? present(value)
    const network =
      key === 'sandbox_workspace_write.network_access' && data.effective.sandbox_mode !== 'workspace-write'
    if (network)
      hint =
        data.effective.sandbox_mode === 'danger-full-access'
          ? '完整存取時直接連網，此設定只適用工作目錄寫入模式。'
          : '這個開關只適用工作目錄寫入模式。'
    const first =
      local === undefined
        ? value === undefined ? '跟隨本機' : '繼承 · ' + label
        : typeof local === 'object' ? label : '恢復繼承'
    const options = values
      ? option('', first, local === undefined || typeof local === 'object' ? '' : local) +
        Object.entries(values).map(([v, l]) => option(v, l, String(local))).join('')
      : ''
    if (key === childAgentLimitKey)
      return `<div class="prefEntry">
       <div><b>${title}</b> <small class="origin">${origin}</small><small>${hint}</small></div>
       <div><div class="row">
        <input type="number" min="1" max="9007199254740991" step="1" inputmode="numeric" data-option="${key}"
          aria-label="${title}" placeholder="沿用 CLI 預設" value="${esc(local ?? '')}">
        <button type="button" class="plain small" data-reset="${key}" title="恢復繼承" aria-label="重設${title}" ${local === undefined ? 'disabled' : ''}>${ico('RotateCcw', 15)}</button>
       </div><small>留白會移除此層覆寫，沿用上層設定或 CLI 預設。</small></div>
      </div>`
    return `<div class="prefEntry">
     <div><b>${title}</b> <small class="origin">${origin}</small><small>${hint}</small>
       ${lock ? `<small class="policyLock">${ico('LockKeyhole', 13)} ${esc(lock)}</small>` : ''}</div>
     <div><div class="row">
       <select data-option="${key}" aria-label="${title}" ${network || locked ? 'disabled' : ''} data-bool="${choices === true}">${options}</select>
       ${model ? `<button type="button" class="plain small" data-pref="refreshModels" title="重新整理模型清單" aria-label="重新整理模型清單">${ico('RefreshCw', 15)}</button>` : ''}
       <button type="button" class="plain small" data-reset="${key}" title="恢復繼承" aria-label="重設${title}" ${local === undefined ? 'disabled' : ''}>${ico('RotateCcw', 15)}</button>
     </div>
     ${model ? `<input id="customModel" aria-label="自訂模型 ID" placeholder="輸入模型 ID，留空恢復繼承" value="${esc(local ?? '')}" hidden>` : ''}
     </div></div>`
  }
  function execution() {
    return `<div class="prefIntro"><div><h2>執行模式</h2><small>套用範本會替換此層的 TOML，工作流程保持不變。</small></div>
      <div class="row">${action('restricted', '受限', 'HardDrive', data.mode === 'restricted' ? 'selected' : '')}
      ${action('development', '完整開發', 'Globe', data.mode === 'development' ? 'selected' : '')}
      ${action('advanced', '自訂', 'CodeXml', data.mode === 'custom' ? 'selected' : '')}</div></div>
      <div class="prefGroup">${profileEntry()}${runtime.map(entry).join('')}</div><div id="runtimeAccount">${accountPanel()}</div>`
  }
  function extensions() {
    return `<div class="prefIntro"><div><h2>工具與擴充功能</h2><small>實際可用項目依本機 CLI、登入和組織政策而定。</small></div>
      ${action('inspect', '檢查本機工具', 'Activity')}</div>
      <div class="prefGroup">${tools.map(entry).join('')}</div>
      <div class="prefIntro"><div><h3>Skills</h3><small>依本機和專案設定載入，可在 TOML 的 [[skills.config]] 指定個別技能。</small></div>${action('advanced', '編輯 TOML', 'CodeXml')}</div>`
  }
  function workflow() {
    const f = data.form
    return `<div class="prefIntro"><div><h2>任務工作流程</h2><small>預覽基準 · ${esc(data.source)}　使用模擬 Issue，不執行腳本。</small></div>
      <div class="row">${action('routes', '預設範本與標籤規則', 'Layers')}${action('source', 'Markdown / YAML', 'CodeXml')}</div></div>
      <small>以下為本機覆寫，於選定工作流程後套用。取代提示會一併移除範本綁定的技能。</small>
      <section class="box pad stack">
      <div class="prefFields"><label>提示詞<select id="promptMode">${[
        ['inherit', '繼承'],
        ['append', '附加'],
        ['replace', '取代'],
      ]
        .map(([k, v]) => option(k, v, f.mode))
        .join('')}</select></label>
      <label>最大回合數<input id="turns" type="number" min="1" placeholder="繼承 · ${data.turns ?? 20}" value="${f.turns ?? ''}"></label>
      <label>腳本逾時（毫秒）<input type="number" id="hookTimeout" min="1" placeholder="繼承 · ${data.timeoutMs ?? 60000}" value="${f.timeoutMs ?? ''}"></label></div>
      <label id="promptField" ${f.mode === 'inherit' ? 'hidden' : ''}>Liquid 提示詞<textarea rows="5" id="template" placeholder="請處理 {{ issue.identifier }}。">${esc(f.body)}</textarea></label>
      <details><summary>可用變數</summary><div class="mono">${['identifier', 'id', 'iid', 'project_id', 'title', 'description', 'labels', 'state', 'assignees', 'url', 'created_at', 'updated_at', 'blocked_by', 'priority', 'branch_name', 'assignee_id', 'native_ref', 'dispatchable'].map((x) => '{{ issue.' + x + ' }}').join('　')}　{{ attempt }}</div></details>
      <div><h3>PowerShell Hooks</h3><small>固定使用離線沙箱，寫入限於該任務的工作目錄。</small></div>
      ${Object.entries(hookNames)
        .map(([k, label]) => {
          const v = f.hooks[k],
            mode = v === undefined ? 'inherit' : v ? 'replace' : 'off'
          return `<div class="hook"><div class="between"><label for="${k}">${label}　<small>${k}</small></label>
          <select id="${k}" data-hook="${k}">${[
            ['inherit', '繼承'],
            ['off', '停用'],
            ['replace', '覆寫'],
          ]
            .map(([k, v]) => option(k, v, mode))
            .join('')}</select></div>
        <textarea class="mono" rows="3" id="script-${k}" ${mode === 'replace' ? '' : 'hidden'}>${esc(v)}</textarea></div>`
        })
        .join('')}</section>
      <div class="between"><h3>生效內容</h3>${action('preview', '更新預覽', 'RefreshCw')}</div>
      <pre class="box pad mono">${esc(data.problem || data.preview)}\n\n${esc(
        Object.entries(data.hooks || {})
          .map(([k, v]) => k + '　' + v)
          .join('\n'),
      )}</pre>`
  }
  function workflowInput() {
    const hooks = {}
    for (const k of Object.keys(hookNames)) {
      const v = $(k).value
      if (v === 'replace' && !$('script-' + k).value.trim()) throw new Error('請輸入腳本或選擇停用。')
      if (v !== 'inherit') hooks[k] = v === 'off' ? '' : $('script-' + k).value
    }
    for (const id of ['turns', 'hookTimeout']) if (!$(id).checkValidity()) throw new Error('請輸入正整數。')
    return {
      mode: $('promptMode').value,
      body: $('template').value,
      turns: $('turns').valueAsNumber || null,
      timeoutMs: $('hookTimeout').valueAsNumber || null,
      hooks,
    }
  }
  function advanced() {
    return `<div class="prefIntro"><div><h2>進階設定</h2><small>只編輯此層覆寫。請用環境變數名稱引用憑證，避免貼上權杖。</small></div>
      <div class="row">${action('toml', 'Codex TOML', '', section === 'toml' ? 'selected' : '')}${action('source', '工作流程', '', section === 'workflow' ? 'selected' : '')}</div></div>
      <div id="prefEditor" class="box"></div>
      <small>${section === 'toml' ? '支援本機 CLI 工作階段選項。 [symphony] 下的 mcp 與 tools_approval 控制外部工具。' : '使用 YAML 標頭設定 prompt_mode、agent.max_turns 及 hooks，正文支援 Liquid。'}</small>`
  }
  function diff() {
    return `<div class="prefIntro"><div><h2>設定差異</h2><small>左側為已儲存版本，右側為本次草稿。生效值包含上層設定。</small></div></div>
      <div id="prefEditor" class="box"></div>
      <details><summary>合併後的執行參數</summary><pre class="mono">${esc(JSON.stringify(data.effective, null, 2))}</pre></details>`
  }
  function diagnosis() {
    const r = inspector
    return `<div class="prefIntro"><div><h2>環境檢查</h2><small>讀取本機設定與已安裝工具，啟動任務後再確認服務連線。</small></div>
      ${action('inspect', '讀取本機環境', 'RefreshCw')}</div>
      <div class="prefIntro"><h3>語系與編碼</h3>${action('encoding', '只檢查語系與編碼', '', 'small')}</div>
      ${encoding ? `<div class="prefGroup" id="encodingReport">${[
        ['Windows 地區 / 介面語系', encoding.culture + ' / ' + encoding.uiCulture],
        ['ANSI 字碼頁', String(encoding.ansi ?? '未知') + (encoding.ansi === 950 ? '（Big5）' : '')],
        ['終端機與工作流程腳本', 'PowerShell ' + encoding.shell],
        ['PowerShell 中文輸入輸出', encoding.terminal],
        ['Git 中文路徑', encoding.git ? '正常' : '檢查失敗'],
        ['Big5（CP950）支援', encoding.big5 ? '可用' : '檢查失敗'],
        ['無 BOM 文字編碼', scope ? (encoding.big5First ? 'Big5 優先' : 'UTF-8 優先') : '依各專案設定，預設 UTF-8 優先'],
      ].map(([name, value]) => `<div class="prefEntry"><b>${name}</b><div>${esc(value)}</div></div>`).join('')}</div>
      <small class="warn">${esc(encoding.warnings.join(' · '))}</small>` : ''}
      ${inspectError ? `<small class="warn">${esc(inspectError)}</small>` : ''}
      ${
        r
          ? `<div class="prefGroup">${[
              ['Codex CLI', r.version],
              ['Windows 沙箱', r.sandbox],
              ['設定來源', r.layers?.map((l) => l.type + (l.active ? '' : '（停用）')).join(' → ')],
              ['MCP 設定', r.mcp?.join('、')],
              ['Apps', r.apps?.join('、')],
              ['Codex Hooks', r.hooks?.join('、')],
              [
                '管理限制',
                Object.entries(r.requirements)
                  .filter(([, v]) => v)
                  .map(([k, v]) => k + ' · ' + v.join(' / '))
                  .join('　'),
              ],
            ]
              .map(([k, v]) => `<div class="prefEntry"><b>${k}</b><div>${esc(v || '—')}</div></div>`)
              .join('')}</div>
       ${['models', 'skills', 'plugins'].map((k) => `<details class="box pad"><summary>${{ models: '模型', skills: 'Skills', plugins: 'Plugins' }[k]} · ${r[k].length}</summary><pre class="mono">${esc(r[k].join('\n'))}</pre></details>`).join('')}
       <small class="warn">${esc(r.warnings.join(' · '))}</small>`
          : ''
      }
      ${accountPanel(true)}
      <div class="prefGroup sourceGrid">
      <b>設定</b><b>本機</b><b>工作區</b><b>專案</b><b>套用政策後</b>
      ${[['default_permissions','權限設定檔'],...runtime, ...tools].map(([k, n]) => `<b>${n}</b>${[get(r?.local, k), get(scope ? data.workspace : data.local, k), scope ? get(data.local, k) : null, actual(k)].map((v) => `<span>${v == null ? '—' : esc(present(v))}</span>`).join('')}`).join('')}
      </div>`
  }

  let changed = false
  let childAgentLimitChanged = false
  async function render() {
    dispose()
    changed = false
    childAgentLimitChanged = false
    nav
      .querySelectorAll('[data-tab]')
      .forEach((b) => (b.className = b.dataset.tab === (page === 'diff' ? 'advanced' : page) ? 'selected' : 'plain'))
    panel.hidden = page === 'general'
    form.hidden = !panel.hidden
    if (panel.hidden) {
      panel.innerHTML = ''
      return
    }
    const content = { runtime: execution, tools: extensions, workflow, advanced, diff, diagnosis }[page]()
    panel.innerHTML =
      toolbar() +
      content +
      `<div class="between prefFoot"><small>儲存在本機，下次執行套用。原始設定檔保持不變。</small>
      ${action('reset', scope ? '清除此專案覆寫' : '還原工作區預設', 'RotateCcw', 'plain small')}</div>`
    if (page === 'runtime') {
      if (catalog) updateModels()
      else refreshModels()
    }
    if ($('prefEditor')) {
      const { settingsEditor } = await import('./editor.js')
      if (!panel.isConnected) return
      const text = ({ toml, workflow }) => '# Codex TOML\n' + toml + '\n\n# WORKFLOW.md\n' + workflow
      buffer = settingsEditor(
        $('prefEditor'),
        page === 'diff' ? text(data.draft) : data.draft[section],
        page === 'diff' ? text(data.original) : null,
        section,
        () => {
          if (!changed) mark(true)
          changed = true
        },
      )
    }
  }
  async function flush() {
    if (!changed && !childAgentLimitChanged) return
    if (childAgentLimitChanged) {
      const input = panel.querySelector(`[data-option="${childAgentLimitKey}"]`)
      const value = normalizePositiveSafeInteger(input.value, input.valueAsNumber, input.validity.badInput)
      if (value === undefined) {
        input.setCustomValidity('請輸入安全範圍內的正整數，或留白沿用 CLI 預設。')
        throw new Error('子 Agent 並行上限必須是正整數。')
      }
      input.setCustomValidity('')
      await load({ edit: { name: childAgentLimitKey, value } })
      childAgentLimitChanged = false
    }
    if (page === 'runtime' && changed) await load({ edit: { name: 'model', value: $('customModel').value.trim() || null } })
    if (page === 'advanced') await load({ draft: { ...data.draft, [section]: buffer.value() } })
    if (page === 'workflow') await load({ form: workflowInput() })
    changed = false
  }
  async function perform(fn) {
    if (busy) return
    busy = true
    panel.inert = true
    nav.inert = true
    const note = $('prefError')
    if (note) note.hidden = true
    try {
      await fn()
    } catch (err) {
      if ($('prefError') && !panel.hidden) {
        $('prefError').textContent = err.message
        $('prefError').hidden = false
        $('prefError').scrollIntoView({ block: 'nearest' })
      } else fail(err)
    } finally {
      busy = false
      panel.inert = false
      nav.inert = false
    }
  }
  async function open(next, routes = false, templateScope = scope) {
    if (templates) {
      if (!templates.canLeave()) return
      dispose()
      data = null
    }
    if (next === 'templates') {
      if (generalDirty || dirty) throw new Error('請先儲存設定再管理範本。')
      const library = await rpc('templateList')
      page = next
      data = null
      dispose()
      panel.hidden = false
      form.hidden = true
      nav.querySelectorAll('[data-tab]').forEach(b => b.className = b.dataset.tab === page ? 'selected' : 'plain')
      panel.innerHTML = '<div id="templateStudio"></div>'
      templates = templateStudio({ $, rpc, esc, ico, state, toast, fail, library, scope: templateScope, routes })
      $('view').scrollTop = 0
      return
    }
    if (next === 'general' && dirty) {
      if (!confirm('放棄尚未儲存的自訂設定？')) return
      data = null
      mark(false)
    } else if (next !== 'general') {
      if (generalDirty) throw new Error('請先儲存一般設定。')
      if (!data) await load()
      else await flush()
    }
    if (next !== 'runtime') catalog = null
    page = next
    await render()
    $('view').scrollTop = 0
  }
  nav.onclick = (e) => {
    const next = e.target.closest('[data-tab]')?.dataset.tab
    if (next) perform(() => open(next))
  }
  panel.oninput = (e) => {
    if (e.target.dataset.option === childAgentLimitKey) {
      e.target.setCustomValidity('')
      childAgentLimitChanged = true
      mark(true)
    }
    if (e.target.id === 'customModel') {
      panel.querySelector('[data-reset=model]').disabled = false
      updateEfforts()
      if (!changed) mark(true)
      changed = true
    }
    if (page === 'workflow' && e.target.id !== 'cfgScope') {
      changed = true
      mark(true)
      if (e.target.id === 'promptMode') $('promptField').hidden = e.target.value === 'inherit'
      if (e.target.dataset.hook) $('script-' + e.target.id).hidden = e.target.value !== 'replace'
    }
  }
  async function edit(name, value) {
    if (name !== 'model') await flush()
    try {
      await load({ edit: { name, value } })
    } catch (err) {
      await render()
      throw err
    }
    await render()
  }
  panel.onchange = (e) => {
    const input = e.target
    if (input.id === 'cfgScope') {
      const next = Number(input.value)
      input.value = String(scope)
      if (dirty && !confirm('放棄尚未儲存的設定，切換範圍？')) return
      perform(async () => {
        const response = await rpc('configurationDraft', { project: next })
        scope = next
        previewState = null
        inspector = null
        encoding = inspectError = null
        catalog = null
        data = response
        mark(false)
        await render()
      })
    } else if (input.dataset.option === 'model' && input.selectedOptions[0]?.hasAttribute('data-custom')) {
      const custom = $('customModel')
      input.title = '自訂模型 ID'
      custom.dataset.editing = 'true'
      custom.hidden = false
      custom.focus()
      custom.select()
      updateEfforts()
    } else if (input.dataset.option === childAgentLimitKey) {
      childAgentLimitChanged = true
      mark(true)
    } else if (input.dataset.option)
      perform(() =>
        edit(
          input.dataset.option,
          input.value === '' ? null : input.dataset.bool === 'true' ? input.value === 'true' : input.value.trim(),
        ),
      )
  }
  panel.onclick = (e) => {
    const b = e.target.closest('button[data-pref],button[data-reset]')
    if (!b) return
    if (b.dataset.pref === 'refreshModels') return refreshModels()
    perform(async () => {
      if (b.dataset.reset) return edit(b.dataset.reset, null)
      const op = b.dataset.pref
      if (op === 'reset') {
        if (!confirm('清除此層所有 Codex 和工作流程覆寫？儲存後生效。')) return
        await load({ draft: blank })
        return render()
      }
      await flush()
      if (op === 'advanced' || op === 'toml' || op === 'source') {
        section = op === 'source' ? 'workflow' : 'toml'
        return open('advanced')
      }
      if (op === 'routes') return open('templates', true)
      if (op === 'diff') return open('diff')
      if (op === 'development' || op === 'restricted') {
        if (data.draft.toml.trim() && !confirm('替換目前這一層的 TOML 設定？')) return
        await load({ preset: op })
      } else if (op === 'refreshEnvironment') {
        await rpc('checkCodex')
        inspector = await request('configurationInspect')
        previewState = inspectError = null
        catalog = null
      } else if (op === 'inspect' || op === 'encoding') {
        b.textContent = '檢查中…'
        encoding = await rpc('encodingInspect', { project: scope })
        if (op === 'inspect') {
          inspector = inspectError = previewState = null
          networkReport = await rpc('codexNetwork')
          try { inspector = await request('configurationInspect') }
          catch (error) { inspectError = 'Codex 檢查失敗。' + error.message }
        }
        return open('diagnosis')
      } else if (op === 'check' || op === 'save') {
        if (data.problem) throw new Error(data.problem)
        if (op === 'check') {
          const result = await request('configurationCheck')
          if (result?.state) previewState = result
          toast(result?.message || 'CLI 設定與工作流程檢查通過')
        } else {
          if (!(await request('configurationSave'))) return
          data = null
          await load()
          toast('設定已儲存，下次執行套用')
        }
      }
      await render()
    })
  }
  panel.onkeydown = (e) => {
    if (e.ctrlKey && e.key.toLowerCase() === 's') {
      e.preventDefault()
      if (templates) templates.save()
      else $('applyPrefs').click()
    }
  }
  return {
    leave,
    dispose,
    openRoutes: (project) => perform(() => open('templates', true, project)),
    updateCodex: (next) => {
      const changedAccount = state.codexRevision !== next.codexRevision
      const changedStatus = JSON.stringify(state.codex) !== JSON.stringify(next.codex)
      state = next
      if (changedAccount) inspector = previewState = catalog = null
      if (page === 'runtime' && (changedAccount || changedStatus)) {
        if ($('runtimeAccount')) $('runtimeAccount').innerHTML = accountPanel()
        if (changedAccount && changed) refreshModels().catch(fail)
        else if (changedAccount && !busy) render().catch(fail)
      } else if (changedAccount && !busy && ['diagnosis', 'tools'].includes(page)) render().catch(fail)
    },
    generalSaved: () => {
      encoding = null
      generalDirty = false
      mark(dirty)
    },
  }
}

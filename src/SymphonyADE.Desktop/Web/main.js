import './main.css'
import { preferences, settingsTabs } from './preferences.js'
import {
  createElement,
  Activity,
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Bot,
  Check,
  ChevronDown,
  ChevronRight,
  CircleCheck,
  CircleDot,
  Clock3,
  Cloud,
  CodeXml,
  Database,
  Eye,
  EyeOff,
  File,
  FileDiff,
  FilePlus2,
  Folder,
  FolderOpen,
  FolderGit2,
  GitBranch,
  GitMerge,
  GitPullRequest,
  Globe,
  HardDrive,
  Inbox,
  KeyRound,
  Layers,
  LayoutDashboard,
  Link2,
  LockKeyhole,
  ListFilter,
  Loader,
  MessageSquare,
  Monitor,
  Moon,
  PanelLeft,
  PanelRight,
  Pause,
  Play,
  Power,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  Send,
  Settings2,
  Square,
  Sun,
  Terminal,
  Trash2,
  UserRound,
  Workflow,
  X,
  ExternalLink,
} from 'lucide'
let prefs
const icons = {
  LockKeyhole,
  Activity,
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Bot,
  Check,
  ChevronDown,
  ChevronRight,
  CircleCheck,
  CircleDot,
  Clock3,
  Cloud,
  CodeXml,
  Database,
  Eye,
  EyeOff,
  File,
  FileDiff,
  FilePlus2,
  Folder,
  FolderOpen,
  FolderGit2,
  GitBranch,
  GitMerge,
  GitPullRequest,
  Globe,
  HardDrive,
  Inbox,
  KeyRound,
  Layers,
  LayoutDashboard,
  Link2,
  ListFilter,
  Loader,
  MessageSquare,
  Monitor,
  Moon,
  PanelLeft,
  PanelRight,
  Pause,
  Play,
  Power,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  Send,
  Settings2,
  Square,
  Sun,
  Terminal,
  Trash2,
  UserRound,
  Workflow,
  X,
  ExternalLink,
}
const $ = (id) => document.getElementById(id)
const escape = (v) =>
  String(v ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;')
const ico = (name, size = 16) =>
  `<span class="ico">${createElement(icons[name], { width: size, height: size, 'stroke-width': 1.7 }).outerHTML}</span>`
$('codexTab').insertAdjacentHTML('afterbegin', ico('Bot', 18))
$('filesTab').insertAdjacentHTML('afterbegin', ico('FolderOpen'))
$('gitTab').insertAdjacentHTML('afterbegin', ico('GitBranch'))
function btn(action, label = '', icon = '', cls = 'plain', value = '', tip = '') {
  return `<button type="button" class="${cls}" data-act="${action}" data-val="${escape(value)}" title="${escape(tip || label)}" aria-label="${escape(tip || label || action)}">${icon ? ico(icon) : ''}${escape(label)}</button>`
}
const logo = `<div class="brand"><svg viewBox="0 0 36 36" fill="none"><rect x="1" y="1" width="34" height="34" rx="10" fill="#7060e7"/><path d="M7 18v3m5-9v12m6-17v22m6-17v12m5-9v3" stroke="white" stroke-width="2.7" stroke-linecap="round"/></svg><span>Symphony<em>ADE</em></span></div>`
const gitlab = `<svg viewBox="0 0 32 32" width="38" height="38"><path fill="#e24329" d="M16 30 2 19Q0 17 1 14L5 2Q6 0 7 3L11 12H21L25 3Q26 0 27 2L31 14Q32 17 30 19Z"/><path fill="#fc6d26" d="M1 14 11 12 16 30 21 12 31 14 16 30Z"/><path fill="#fca326" d="M1 14 16 30 2 19Q0 17 1 14M31 14 16 30 30 19Q32 17 31 14"/></svg>`
const phases = {
  Queued: '排隊中',
  Running: '執行中',
  Waiting: '等待回答',
  Editing: '人工接手',
  Retry: '等待重試',
  Failed: '失敗',
  Paused: '已中斷',
  NoChanges: '沒有變更',
  Review: '待審查',
  Publishing: '發佈中',
  Uncertain: '待核對',
  Published: '已發佈',
  Merged: '已合併',
  Ineligible: '已停止',
}
const tone = {
  Running: 'accent',
  Waiting: 'warn',
  Retry: 'warn',
  Failed: 'bad',
  Review: 'good',
  Uncertain: 'warn',
  Merged: 'good',
}
function pill(phase, label = phases[phase] || '待派工') {
  return `<span class="pill ${tone[phase] || 'muted'}"><i class="dot"></i>${label}</span>`
}
function jobPill(job) {
  if (job.deleting) return pill('Retry', '正在刪除')
  if (job.deletePending) return pill('Failed', '刪除待重試')
  return pill(job.phase, job === current && job.phase === 'Waiting' ? waitingLabel() : undefined)
}
function deleteControl(job) {
  if (job.deleting) return '<span class="muted" role="status">正在刪除…</span>'
  if (!job.canDelete) return ''
  const label = job.deletePending ? '重試刪除本機任務' : '刪除本機任務'
  const warning = (job.work || job.phase === 'Running') && !job.cleanedAt ? '含未提交及忽略檔案，無法復原' : '刪除本機紀錄，無法復原'
  return `<div class="deleteTask">${btn('deleteJob', label, 'Trash2', 'small', job.key,
    `${label} · ${job.path} #${job.iid}（${warning}）`)}<small>${warning}</small></div>`
}
function waitingLabel() {
  return state.request && state.request.kind !== 'input' ? '等待核准' : phases.Waiting
}
const date = (x) => (x ? new Date(x).toLocaleString('zh-TW', { hour12: false }) : '—')
const size = (n) =>
  n == null ? '—' : n > 1073741824 ? (n / 1073741824).toFixed(2) + ' GB' : (n / 1048576).toFixed(1) + ' MB'
const empty = (title, desc, icon = 'Inbox') =>
  `<div class="empty">${ico(icon, 26)}<h3>${escape(title)}</h3><p>${escape(desc)}</p></div>`
const field = (id, name, value, type = 'text', attrs = '') =>
  `<label>${name}<input id="${id}" type="${type}" value="${escape(value)}" ${attrs}></label>`
const check = (id, name, on) =>
  `<label><input type="checkbox" id="${id}" ${on ? 'checked' : ''}>${escape(name)}</label>`
let sequence = 0,
  pending = new Map(),
  profiles = [],
  profile,
  loginInfo,
  group,
  projects = [],
  current,
  state,
  key = '',
  screen = 'dashboard',
  refreshTimer,
  toastTimer,
  workspace = false,
  version = 0
let editor,
  studioKey = '',
  dark = true,
  setupStep = 0,
  setupRoot = '',
  remember = true
function rpc(action, args = {}) {
  return new Promise((resolve, reject) => {
    const id = ++sequence
    pending.set(id, { resolve, reject })
    window.chrome.webview.postMessage({ id, action, args: { key, ...args } })
  })
}
function toast(text) {
  const target = $('modal').open ? $('dialogError') : $('setup').hidden ? $('toast') : $('loginError')
  if (!target) return
  target.textContent = text
  target.hidden = false
  clearTimeout(toastTimer)
  if (target.id === 'toast') toastTimer = setTimeout(() => (target.hidden = true), 5600)
}
function fail(error) {
  toast(error?.message || String(error))
}
window.addEventListener('unhandledrejection', (e) => fail(e.reason))
window.chrome.webview.addEventListener('message', ({ data }) => {
  if (data.id) {
    const p = pending.get(data.id)
    pending.delete(data.id)
    if (p) data.error ? p.reject(new Error(data.error)) : p.resolve(data.result)
    return
  }
  if (data.type === 'updated' && workspace) {
    clearTimeout(refreshTimer)
    refreshTimer = setTimeout(refresh, 160)
  }
  if (data.type === 'notice') toast(data.text)
  if (data.type === 'event' && data.key === studioKey) {
    if (incoming) incoming.push(data)
    else message(data)
  }
  if (data.type === 'terminal' || data.type === 'termClosed') editor?.termEvent(data)
})
function theme(value) {
  dark = value
  document.documentElement.classList.toggle('light', !value)
  editor?.theme(dark)
}
function waves() {
  let paths = ''
  for (let n = 0; n < 42; n++) {
    let p = ''
    for (let x = -10; x <= 660; x += 4) {
      const y =
        200 +
        Math.sin((x + n * 3) / 76) * Math.sin((x - 130) / 173) * 120 +
        Math.sin(x / 46 + n / 12) * 21 +
        (n - 20) * 1.45
      p += (x === -10 ? 'M' : 'L') + x + ' ' + y.toFixed(1)
    }
    paths += `<path d="${p}" opacity="${(0.38 + 0.5 * Math.sin((Math.PI * n) / 42)).toFixed(2)}"/>`
  }
  return `<svg class="art" viewBox="0 0 650 400" preserveAspectRatio="none"><defs><linearGradient id="line"><stop stop-color="#717fff"/><stop offset=".32" stop-color="#64deea"/><stop offset=".64" stop-color="#ada2ff"/><stop offset="1" stop-color="#a366fb"/></linearGradient></defs><g stroke="url(#line)" stroke-width="1.15" fill="none">${paths}</g></svg>`
}
const wave = waves()
function setup(step = 0) {
  setupStep = step
  $('app').hidden = true
  editor?.visibility()
  $('setup').hidden = false
  const steps = ['登入 GitLab', '選擇群組', '工作區設定']
  let content = ''
  if (step === 0) {
    content = `<div>${gitlab}<h1>連線至 GitLab</h1><p>使用個人存取權杖登入你的 GitLab 伺服器。</p></div>
    ${profiles.length ? `<label>最近的工作區<select id="profile"><option value="">新增工作區</option>${profiles.map((p, i) => `<option value="${i}" ${p === profile ? 'selected' : ''}>${escape(p.group.path)} · ${escape(p.root)}</option>`).join('')}</select></label>` : ''}
    <label>GitLab 網址<div class="row field">${ico('Globe')}<input type="url" id="url" placeholder="https://gitlab.example.com" value="${escape(profile?.server.url)}" required autocomplete="off"></div></label>
    <label>個人存取權杖<div class="row field">${ico('KeyRound')}<input type="password" id="token" placeholder="${profile?.remember ? '使用已儲存的權杖' : 'glpat-…'}" autocomplete="new-password" ${profile?.remember ? '' : 'required'}>${btn('reveal', '', 'Eye', 'plain', '', '顯示或隱藏權杖')}</div><small>需要 <code>api</code> 權限，僅支援個人帳號。</small></label>
    <div class="between">${check('remember', '在這台電腦記住我', profile?.remember ?? false)}<details><summary>私人 CA 憑證</summary><div class="row"><input id="ca" placeholder="PEM 檔案" value="${escape(profile?.server.caFile)}">${btn('pick', '', 'FolderOpen', '', 'ca', '選擇憑證')}</div></details></div>`
  } else if (step === 1) {
    content = `<div><h1>選擇 GitLab 群組</h1><p>${escape(loginInfo.account.name)} · 僅顯示可開發的直屬專案所屬群組。</p></div>
    <div class="row field">${ico('Search')}<input id="groupSearch" placeholder="搜尋群組路徑"></div><div class="picker" id="groupList">${loginInfo.groups.map((g) => `<button type="button" data-act="choose" data-val="${g.id}"><div class="between"><span>${ico('FolderGit2')}　${escape(g.path)}</span>${ico('ChevronRight')}</div></button>`).join('')}</div>`
  } else {
    content = `<div><h1>設定工作區</h1><p>${escape(group.path)} · 為每個 Issue 建立獨立的 Git Worktree。</p></div>
    <label>工作區資料夾<div class="row"><input id="root" required placeholder="選擇本機資料夾" value="${escape(setupRoot)}">${btn('pick', '瀏覽', 'FolderOpen', '', 'root')}</div></label>
    <div><div class="between"><h3>加入專案</h3>${btn('toggleAll', '全選 / 取消', '', 'plain small')}</div>
    <div class="picker">${projects.map((p) => `<label><input type="checkbox" class="pickProject" value="${p.id}" ${profile?.projects.some((x) => x.id === p.id) ? 'checked' : ''}>${escape(p.path)}</label>`).join('')}</div></div>
    <small>新專案預設為手動派工。登入後可在設定中開啟自動派工。</small>`
  }
  $('setup').innerHTML =
    `<section class="splash">${logo}${wave}<div class="bottom"><h1>從 Issue 到草稿 MR</h1><p>在同一個工作區追蹤多個專案，與 Codex 協作，審查程式碼後再發佈。</p>
 <div class="steps">${steps.map((s, i) => `<span class="${i <= step ? 'now' : ''}"><b>${i < step ? '✓' : i + 1}</b>${s}</span>`).join('<i></i>')}</div></div></section>
 <section class="setupRight"><header class="between"><div>${step ? btn('back', '上一步', 'ArrowLeft') : workspace ? btn('return', '回到工作區', 'ArrowLeft') : ''}</div><div class="row">${btn('theme', '', dark ? 'Sun' : 'Moon', 'plain', '', '切換主題')}${btn('quit', '', 'Power', 'plain', '', '結束程式')}</div></header>
 <form class="stack" id="setupForm">${content}<div id="loginError"></div>${step === 1 ? '' : `<button class="primary" id="next">${step ? '開啟工作區' : '驗證並繼續'} ${ico('ArrowRight')}</button>`}</form></section>`
  $('setupForm').onsubmit = async (ev) => {
    ev.preventDefault()
    if (step === 1) return
    const b = $('next')
    b.disabled = true
    b.textContent = step === 0 ? '驗證中…' : '正在同步…'
    try {
      if (step === 0) {
        remember = $('remember').checked
        loginInfo = await rpc('login', {
          url: $('url').value,
          token: $('token').value,
          ca: $('ca').value,
          profile: profile?.root || '',
        })
        $('token').value = ''
        setup(1)
      } else {
        const selected = [...document.querySelectorAll('.pickProject:checked')].map((x) => Number(x.value))
        if (!selected.length) throw new Error('請至少選擇一個專案。')
        setupRoot = $('root').value
        const mapped = selected.map((id) =>
          profile?.root === setupRoot
            ? (profile?.projects.find((p) => p.id === id) ?? { id, auto: false, target: '' })
            : { id, auto: false, target: '' },
        )
        const result = await rpc('open', { root: setupRoot, projects: mapped, remember, dark })
        editor?.clear(true)
        studioKey = ''
        workspace = true
        key = ''
        screen = 'dashboard'
        enter(result)
      }
    } finally {
      b.disabled = false
      b.textContent = step ? '開啟工作區' : '驗證並繼續'
    }
  }
  if ($('profile'))
    $('profile').onchange = (e) => {
      profile = profiles[e.target.value]
      setupRoot = profile?.root || ''
      setup()
    }
  if ($('groupSearch'))
    $('groupSearch').oninput = (e) => {
      for (const b of $('groupList').children)
        b.hidden = !b.textContent.toLowerCase().includes(e.target.value.toLowerCase())
    }
}

const navItems = [
  ['dashboard', '工作總覽', 'LayoutDashboard'],
  ['issues', 'Issues', 'Inbox'],
  ['worktrees', 'Worktrees', 'Layers'],
  ['merges', 'Merge Requests', 'GitPullRequest'],
  ['settings', '工作區設定', 'Settings2'],
]
let layout, layoutKey
function restoreLayout(cfg) {
  layoutKey = 'studio:' + JSON.stringify([cfg.server.url, cfg.user.id, cfg.group.id, cfg.root])
  let saved
  try {
    saved = JSON.parse(localStorage.getItem(layoutKey))
  } catch {
    // A corrupt preference or disabled storage should not block opening the workspace.
  }
  layout = {
    compact: saved?.compact === true,
    studioCompact: saved?.studioCompact !== false,
    rightHidden: saved?.rightHidden === true,
    side: saved?.side === 'git' ? 'git' : 'files',
  }
}
function changeLayout(patch) {
  Object.assign(layout, patch)
  try {
    localStorage.setItem(layoutKey, JSON.stringify(layout))
  } catch {
    toast('無法儲存版面偏好，本次工作階段仍可使用。')
  }
  drawNavigation()
  timing()
  editor?.visibility()
}
function project(id) {
  return state.projects.find((p) => p.id === id)
}
function enter(result) {
  $('setup').hidden = true
  $('app').hidden = false
  state = result
  restoreLayout(state.cfg)
  theme(state.cfg.dark)
  draw(true)
}
async function refresh(reset = false) {
  if (!workspace || !$('setup').hidden) return
  const n = ++version
  const result = await rpc('state')
  if (n !== version) return
  state = result
  draw(reset)
}
function codexButton() {
  const r = state.codex
  if (!r) return ''
  const changed = r.state === 'Changed'
  const used = Math.max(-1, ...(r.usage?.windows || []).map(w => w.used))
  const account = r.identity
  const labels = [account?.plan || account?.method, account?.workspace]
  if (used >= 0) labels.push(`剩餘 ${Math.round(100 - used)}%`)
  const title = [account?.email, ...labels, r.message, '按一下重新檢查'].filter(Boolean).join(' · ')
  const status = changed ? '確認新帳號' : state.checkingCodex ? '檢查中…' : !r.canRun ? '派工暫停' :
    labels.filter(Boolean).join(' · ') || '已就緒'
  const tone = !r.canRun || used >= 95 ? 'bad' : used >= 80 || r.state === 'Restricted' ? 'warn' : 'good'
  return `<button class="plain small" id="codexState" data-act="${changed ? 'confirmCodex' : 'checkCodex'}"
     title="${escape(title)}" ${state.checkingCodex ? 'disabled' : ''}>
     <span class="dot ${tone}"></span><span class="trim">Codex · ${escape(status)}</span></button>`
}
function drawNavigation() {
  const studio = screen === 'studio'
  const compact = studio ? layout.studioCompact : layout.compact
  const navItem = ([id, label, icon]) =>
    btn('nav', compact ? '' : label, icon, screen === id ? 'selected' : 'plain', id, label)
  $('app').classList.toggle('compact', compact)
  $('studio').classList.toggle('wide', layout.rightHidden)
  $('inspector').hidden = layout.rightHidden
  for (const name of ['files', 'git']) {
    $(name).hidden = layout.side !== name
    $(name + 'Tab').setAttribute('aria-selected', String(layout.side === name))
    $(name + 'Tab').tabIndex = layout.side === name ? 0 : -1
  }
  const cfg = state.cfg,
    active = state.jobs.filter((j) => ['Running', 'Waiting', 'Review', 'Editing'].includes(j.phase) && j.eligible)
  const navScroll = $('nav').querySelector('.project-list')?.scrollTop || 0
  $('nav').innerHTML =
    `${logo}<button class="workspace" data-act="switch" title="切換工作區 · ${escape(cfg.group.path)}" aria-label="切換工作區"><span class="avatar">${escape(cfg.group.path[0].toUpperCase())}</span>
  <span class="grow trim" style="text-align:left">${escape(cfg.group.path)}<br><small>${escape(cfg.user.username)}</small></span>${ico('ChevronDown', 14)}</button>
  ${navItems.slice(0, 4).map(navItem).join('')}<div class="label">專案 · ${state.projects.length}</div><div class="project-list">
  ${compact ? btn('left', '', 'FolderGit2', studio ? 'selected' : 'plain', '', '展開專案和任務') : state.projects
    .map(
      (
        p,
      ) => `<button class="plain" data-act="project" data-val="${p.id}" title="${escape(p.path)}">${ico('FolderGit2')}<span class="trim">${escape(p.path.split('/').pop())}</span></button>
  ${active
    .filter((j) => j.key.startsWith(p.id + ':'))
    .map(
      (j) =>
        `<button data-act="task" data-val="${j.key}" class="${key === j.key && studio ? 'selected' : 'plain'}"><span class="dot ${tone[j.phase] || 'muted'}"></span><span class="trim">#${j.iid} ${escape(j.title)}</span></button>`,
    )
    .join('')}`,
    )
    .join('')}</div>
  ${navItem(navItems[4])}<hr>${btn('quit', compact ? '' : '結束程式', 'Power', 'plain', '', '結束程式')}`
  $('nav').querySelector('.project-list').scrollTop = navScroll
  const name = navItems.find((n) => n[0] === screen)?.[1] || '開發工作台'
  $('top').innerHTML =
    `${btn('left', '', 'PanelLeft', 'plain', '', compact ? '展開導覽列' : '收合導覽列')}
    ${studio ? '' : `<span class="trim">${escape(cfg.group.path)}</span>${ico('ChevronRight', 14)}`}
    <b class="trim">${studio ? escape((current?.path || '') + ' #' + (current?.iid || '')) : name}</b>
  <div class="grow"></div>${codexButton()}${studio ? jobPill(current) : ''}<small id="countdown"></small>${btn('sync', state.busy ? '同步中' : '立即同步', 'RefreshCw', 'small')}${btn('theme', '', dark ? 'Sun' : 'Moon', 'plain small', '', '切換主題')}
  ${studio ? btn('right', '', 'PanelRight', 'plain', '', layout.rightHidden ? '展開右側欄' : '收合右側欄') : ''}`
  const left = $('top').querySelector('[data-act=left]')
  left.setAttribute('aria-controls', 'nav')
  left.setAttribute('aria-expanded', String(!compact))
  if (studio) {
    const right = $('top').querySelector('[data-act=right]')
    right.setAttribute('aria-controls', 'inspector')
    right.setAttribute('aria-expanded', String(!layout.rightHidden))
  }
}
function draw(reset = false) {
  current = state.jobs.find((j) => j.key === key)
  if (screen === 'studio' && !current) {
    clearDeletedTask(key)
    screen = 'issues'
    reset = true
  }
  if (screen === 'studio' && !current?.eligible && !state.selected && !editor?.dirty()) {
    screen = 'dashboard'
    key = ''
    reset = true
  }
  const studio = screen === 'studio', cfg = state.cfg
  $('studio').inert = studio && current.deleting
  drawNavigation()
  const blocked = state.codex?.canRun === false
  const notices = [state.notice, blocked && state.codex.message, blocked && state.recheckAt && '下次檢查 ' + date(state.recheckAt)].filter(Boolean)
  $('notice').hidden = !notices.length
  $('notice').textContent = notices.join('　')
  $('status').innerHTML =
    `<span class="dot ${state.fresh ? 'good' : 'warn'}"></span>${escape(cfg.server.url)} <span>·</span> ${escape(cfg.user.username)}
 <span class="grow trim">${studio ? escape(current?.branch) : escape(cfg.root)}</span> ${studio ? `${current.tokens.toLocaleString('zh-TW')} tokens <span id="elapsed"></span>` : ''} 上次同步 ${date(state.last)}`
  $('view').hidden = studio
  $('studio').hidden = !studio
  timing()
  if (studio) {
    syncStudio().catch(fail)
    return
  }
  editor?.visibility()
  if (screen === 'settings' && !reset && $('saveSettings')) {
    prefs?.updateCodex(state)
    return
  }
  if ($('search') === document.activeElement && !reset) return
  let content =
    screen === 'worktrees'
      ? worktrees()
      : screen === 'settings'
        ? settings()
        : screen === 'merges'
          ? merges()
          : dashboard()
  $('view').innerHTML = `<section>${content}</section>`
  if ($('search'))
    $('search').oninput = (e) => {
      const v = e.target.value
      clearTimeout(refreshTimer)
      refreshTimer = setTimeout(() => filter(v, state.scope, 1, true), 250)
    }
  if ($('saveSettings')) {
    prefs?.dispose()
    prefs = preferences({ $, rpc, esc: escape, ico, state, toast, fail })
    $('saveSettings').onsubmit = saveSettings
    const input = $('codexPath')
    input.oninput = () => {
      if (input.value.trim()) setCodexMode('manual', '手動指定')
      else setCodexMode('auto', '儲存後將自動偵測')
    }
    if (input.value.trim()) input.oninput()
    else detectCodex()
  }
}
async function filter(search = '', scope = '', page = 1, focus = false) {
  const n = ++version
  const v = await rpc('filter', { search, scope, page })
  if (n !== version) return
  state = v
  draw(true)
  if (focus && $('search')) {
    $('search').focus()
    $('search').setSelectionRange(search.length, search.length)
  }
}
function timing() {
  if (!$('countdown')) return
  $('countdown').textContent = state.busy
    ? '同步 GitLab…'
    : state.next
      ? '下次同步 ' + Math.max(0, Math.ceil((Date.parse(state.next) - Date.now()) / 1000)) + ' 秒'
      : '手動同步'
  if ($('elapsed') && current?.startedAt && current.phase === 'Running')
    $('elapsed').textContent = '· ' + Math.floor((Date.now() - Date.parse(current.startedAt)) / 1000) + ' 秒'
}
setInterval(timing, 1000)
function metric(label, num, icon, cls = 'accent') {
  return `<div class="metric"><div class="between"><span class="muted">${label}</span><span class="${cls}">${ico(icon, 19)}</span></div><b>${num}</b></div>`
}
function issueRow(i) {
  const j = state.jobs.find((x) => x.key === i.key)
  return `<div class="item" data-act="task" data-val="${i.key}">
   <span class="good">${ico('CircleDot', 19)}</span>
   <div class="grow"><h3 class="trim">${escape(i.title)}</h3><span class="mono">${escape(project(i.projectId)?.path)} #${i.iid}</span></div>
   <span class="pill muted">symphony:ready</span>${j ? jobPill(j) : pill(null, i.manualOnly ? '等待手動派工' : '待派工')}
   ${btn('task', j ? '開啟' : '派工', j ? 'ArrowRight' : 'Play', 'small', i.key)}</div>`
}
function dashboard() {
  const jobs = state.jobs.filter((j) => j.eligible),
    count = (phase) => jobs.filter((j) => j.phase === phase).length
  const scope = state.scope ? project(Number(state.scope))?.path : ''
  const overview = screen === 'dashboard'
  const focus = jobs.filter((j) => ['Waiting', 'Failed', 'Review', 'Uncertain'].includes(j.phase))
  return `<div class="between"><div><h1>${overview ? '工作總覽' : escape(scope || 'Issues')}</h1>
 <p>${overview ? '追蹤各專案的開發進度，接手需要你處理的任務。' : '已指派給你且標有 symphony:ready 的開啟中 Issue。'}</p></div>
 ${overview ? btn('nav', '管理派工', 'Settings2', '', 'settings') : scope ? btn('nav', '全部專案', 'ArrowLeft', '', 'issues') : ''}</div>
 ${
   overview
     ? `<div class="metrics">${metric('符合資格的 Issue', state.total, 'Inbox')}${metric('執行中', count('Running'), 'Activity', 'good')}${metric('等待回答', count('Waiting'), 'MessageSquare', 'warn')}${metric('待審查', count('Review'), 'FileDiff')}</div>
 ${
   focus.length
     ? `<h3>需要你處理</h3><div class="box">${focus
         .slice(0, 5)
         .map(
           (j) =>
             `<div class="item" data-act="task" data-val="${j.key}">${jobPill(j)}<b class="trim">${escape(j.path)} #${j.iid}</b><span class="muted trim grow">${escape(j.note)}</span>${ico('ChevronRight')}</div>`,
         )
         .join('')}</div>`
     : ''
 }`
     : ''
 }
 <div class="heading between"><h2>${overview ? '指派給我的 Issue' : '工作清單'} <small>${state.filtered}</small></h2>
 <div class="field row">${ico('Search')}<input id="search" placeholder="搜尋專案、標題或 #編號" value="${escape(state.search)}"></div></div>
 <div class="box">${state.issues.map(issueRow).join('') || empty(state.search ? '找不到符合的結果' : '目前沒有符合條件的 Issue', '請在 GitLab 將 Issue 指派給本人，並加上 symphony:ready 標籤。')}</div>
 <div class="between"><small>每頁 50 筆 · 依建立時間排序</small><div class="end">${state.page > 1 ? btn('page', '上一頁', 'ArrowLeft', 'small', state.page - 1) : ''} <small>${state.page} / ${Math.max(1, Math.ceil(state.filtered / 50))}</small> ${state.filtered > state.page * 50 ? btn('page', '下一頁', 'ArrowRight', 'small', state.page + 1) : ''}</div></div>`
}
function merges() {
  const jobs = state.jobs.filter((j) => j.mr || j.phase === 'Uncertain' || j.phase === 'Publishing')
  return `<h1>Merge Requests</h1><p>追蹤本工作區的草稿、合併結果與待核對的發佈。</p><div class="box">${
    jobs
      .map(
        (j) => `<div class="item">${ico('GitPullRequest', 20)}
 <div class="grow"><h3 class="trim">${escape(j.path)} #${j.iid} ${j.mr ? ' · !' + j.mr.iid : ''}</h3><div class="mono">${escape(j.branch)} → ${escape(j.target)}</div><small>${escape(j.note)}</small></div>${pill(j.phase)}
 ${j.mr ? btn('link', j.mr.state, 'ExternalLink', '', j.mr.url) : j.phase === 'Uncertain' ? btn('reconcile', '核對結果', 'RefreshCw', '', j.key) : ''}</div>`,
      )
      .join('') || empty('尚無合併請求', '在審查頁核准後，這裡會顯示 GitLab 草稿 MR。', 'GitMerge')
  }</div>`
}
function worktrees() {
  const jobs = state.jobs.filter((j) => j.work),
    unavailable = state.jobs.filter((j) => !j.work && !j.eligible && (j.canDelete || j.deleting)),
    local = jobs.filter((j) => !j.cleanedAt),
    scanned = local.filter((j) => j.inspection)
  const candidates = scanned.filter((j) => !j.blocked && j.inspection.safe)
  const sum = (list) => size(list.reduce((acc, j) => acc + j.inspection.bytes, 0))
  return `<div class="between"><div><h1>Worktree 管理</h1><p>${state.cfg.autoClean ? 'MR 合併後保留 ' + state.cfg.retentionDays + ' 天' : '自動清理已關閉'} · 清理後保留分支及審查版本。</p></div>
 <div class="actions">${btn('nav', '清理設定', 'Settings2', '', 'settings')}${btn('scan', '重新掃描', 'RefreshCw', 'primary')}</div></div>
 <div class="metrics">${metric('本機 Worktree', local.length, 'Layers')}${metric('已掃描空間', scanned.length ? sum(scanned) : '—', 'Database')}
 ${metric('到期可清理', candidates.length, 'Trash2', 'good')}${metric('預估可釋放', scanned.length ? sum(candidates) : '—', 'HardDrive', 'good')}</div>
 <div class="between"><h2>工作目錄</h2><div class="actions">${btn('cleanSelected', '清理選取項目', 'Trash2', '')}${btn('cleanAll', '清理到期項目', 'Trash2', '')}</div></div>
 <div class="box">${
   jobs
     .map((j) => {
       const check = j.inspection
       const reason = j.deleting || j.deletePending ? j.note : j.cleanedAt
         ? '已清理'
         : check?.blocker ||
           (check?.extra?.length
             ? '額外檔案 ' + check.extra.length + ' 筆'
             : j.blocked || (!check && j.cleanupWarning) || '已到期')
       return `<div class="item worktree"><input type="checkbox" class="cleanItem" value="${j.key}" ${j.manual || j.deleting || j.deletePending || check?.blocker ? 'disabled' : ''}>
   <div class="grow"><h3 class="trim">${escape(j.path)} #${j.iid}</h3><div class="mono trim" title="${escape(j.work)}">${escape(j.work)}</div>
   <small>${escape(reason)} ${j.due && !j.cleanedAt ? ' · 清理時間 ' + date(j.due) : ''}</small>
   ${check?.extra?.length && !j.cleanedAt ? `<details><summary>查看額外檔案</summary><div class="wrap mono">${escape(check.extra.join('\n'))}</div></details>` : ''}</div>
   <span class="mono">${j.cleanedAt ? '—' : size(check?.bytes)}</span>${jobPill(j)}
   ${j.deleting || j.deletePending ? '' : j.cleanedAt ? btn('restore', '重建', 'RotateCcw', 'small', j.key) : btn('folder', '', 'FolderOpen', 'plain small', j.key, '開啟目錄') + (j.manual ? '' : btn('clean', '清理', 'Trash2', 'small', j.key))}
   ${deleteControl(j)}</div>`
     })
     .join('') || empty('尚無工作目錄', '啟動 Issue 後會自動建立獨立的 Git Worktree。', 'Layers')
 }</div>${unavailable.length ? `<h2>沒有工作目錄的本機任務</h2><div class="box">${unavailable.map((j) =>
    `<div class="item worktree"><div class="grow"><h3 class="trim">${escape(j.path)} #${j.iid}</h3>
    <small>${escape(j.title)}</small></div>${jobPill(j)}${deleteControl(j)}</div>`).join('')}</div>` : ''}`
}
function settings() {
  const c = state.cfg,
    min = c.pollSeconds % 60 === 0
  return `<div class="between"><div><h1>工作區設定</h1><p>${escape(c.root)}</p></div>${btn('switch', '切換工作區', 'FolderOpen', '')}</div>
 ${settingsTabs(ico)}
 <form id="saveSettings"><div class="grid2"><section class="box pad stack"><h2>GitLab 同步</h2>
 ${check('sync', '自動同步', c.sync)}<div class="row">${field('seconds', '輪詢間隔', min ? c.pollSeconds / 60 : c.pollSeconds, 'number', 'min="1" required')}
 <label>單位<select id="unit"><option value="1">秒</option><option value="60" ${min ? 'selected' : ''}>分鐘</option></select></label></div>
 <small>所有專案共用，儲存後立即生效。<br>上次成功同步　${date(state.last)}<br>下次預計同步　${date(state.next)}</small></section>
 <section class="box pad stack"><h2>Worktree 自動清理</h2>
 ${check('autoClean', '啟用自動清理', c.autoClean)}${field('days', 'MR 合併後保留天數', c.retentionDays, 'number', 'min="0" max="3650" required')}
 <small>0 天表示確認合併後即可清理。含額外檔案的工作目錄將保留並提醒。</small></section></div>
 <section class="box pad stack"><h2>Agent 執行</h2><div class="grid2">
 ${field('max', '全域並行數', c.maxAgents, 'number', 'min="1" max="32" required')}${field('perProject', '每個專案並行數', c.perProject, 'number', 'min="1" max="32" required')}</div>
 <div><div class="row"><label for="codexPath">Codex 執行檔</label><small id="codexStatus" role="status"></small></div>
 <div class="row"><input id="codexPath" aria-describedby="codexStatus" placeholder="自動尋找 codex.exe" spellcheck="false" value="${escape(c.codexPath)}">
 ${btn('pick', '瀏覽', 'FolderOpen', '', 'codexPath')}${btn('detectCodex', '重新偵測', 'RefreshCw', '')}</div></div></section>
 <section class="box pad stack"><h2>專案派工</h2><small>啟用後，指派給本人且具有 symphony:ready 的 Issue 將自動啟動。</small>
 ${c.projects
   .map(
     (p) => `<div class="grid2 projectSettings">${check('auto' + p.id, project(p.id)?.path || '專案 ' + p.id, p.auto)}
 ${field('branch' + p.id, '目標分支', p.target, 'text', 'placeholder="' + escape(project(p.id)?.defaultBranch || '專案預設分支') + '"')}
 <label>無 BOM 文字編碼<select id="encoding${p.id}"><option value="utf8">UTF-8 優先</option>
 <option value="big5" ${p.big5First ? 'selected' : ''}>Big5 優先</option></select></label>
 ${btn('labelRoutes', '標籤規則', 'Workflow', 'small', p.id, '設定 GitLab 標籤對應的工作流程與 Skills')}</div>`,
   )
   .join('')}</section>
 <div class="end"><button class="primary">${ico('Save')}儲存設定</button></div></form>`
}
function setCodexMode(mode, message, tone = '') {
  const input = $('codexPath'),
    status = $('codexStatus')
  input.dataset.mode = mode
  input.title = input.value
  status.textContent = message
  status.className = tone
}
async function detectCodex() {
  const input = $('codexPath'),
    button = document.querySelector('[data-act=detectCodex]')
  button.disabled = true
  input.value = ''
  setCodexMode('detecting', '正在偵測…')
  try {
    const path = await rpc('detectCodex')
    if (!input.isConnected || input.dataset.mode !== 'detecting') return
    input.value = path || ''
    if (path) setCodexMode('auto', '已自動偵測', 'good')
    else setCodexMode('auto', '找不到 Codex CLI，請手動指定', 'warn')
  } catch (error) {
    if (!input.isConnected || input.dataset.mode !== 'detecting') return
    setCodexMode('auto', '偵測失敗，請重試或手動指定', 'warn')
    fail(error)
  } finally {
    button.disabled = false
  }
}
async function saveSettings(e) {
  e.preventDefault()
  const n = (id) => Number($(id).value)
  const projects = state.cfg.projects.map((p) => ({
    id: p.id,
    auto: $('auto' + p.id).checked,
    target: $('branch' + p.id).value.trim(),
    big5First: $('encoding' + p.id).value === 'big5',
  }))
  await rpc('settings', {
    projects,
    dark,
    seconds: n('seconds') * n('unit'),
    sync: $('sync').checked,
    days: n('days'),
    autoClean: $('autoClean').checked,
    max: n('max'),
    perProject: n('perProject'),
    codexPath: $('codexPath').dataset.mode === 'manual' ? $('codexPath').value.trim() : '',
  })
  prefs.generalSaved()
  toast('設定已儲存')
  await refresh(true)
}

import '@xterm/xterm/css/xterm.css'
let loadingEditor, incoming, follow = true, questionKey = ''
$('conversation').onscroll = ({ target }) => {
  if (target.clientHeight) follow = target.scrollHeight - target.scrollTop - target.clientHeight < 70
}
function followChat() {
  if (follow && !$('chat').hidden) $('conversation').scrollTop = $('conversation').scrollHeight
}
async function history(task) {
  const buffer = incoming = []
  try {
    const entries = await rpc('history', { key: task })
    if (incoming === buffer) for (const e of entries) message(e, false)
  } finally {
    if (incoming === buffer) {
      incoming = null
      for (const e of buffer) message(e, false)
      followChat()
    }
  }
}
function clearDeletedTask(task) {
  if (task === key) {
    key = ''
    current = undefined
  }
  if (task !== studioKey) return
  studioKey = questionKey = ''
  incoming = null
  editor?.clear()
  for (const id of ['messages', 'chathead', 'reply', 'chatbuttons', 'files', 'gitSummary']) $(id).replaceChildren()
  $('instruction').value = ''
  $('waiting').hidden = true
}
async function syncStudio() {
  const job = current,
    task = key,
    detail = state.detail
  if (!job) return
  const first = studioKey !== task
  if (first) {
    editor?.clear()
    studioKey = task
    questionKey = ''
    follow = true
    $('messages').replaceChildren()
    $('instruction').value = ''
    history(task).catch(fail)
  }
  const expanded = !first && $('chathead').querySelector('details')?.open
  $('chathead').innerHTML = `<details ${expanded ? 'open' : ''}>
    <summary title="展開或收合 Issue 說明">${ico('CircleDot', 18)}<span class="grow">${escape(job.title)}</span>${ico('ChevronDown')}</summary>
    <p class="wrap">${escape(detail?.description || '這張 Issue 沒有說明。')}</p></details>
    ${job.note ? `<small class="wrap">${escape(job.note)}</small>` : ''}`
  if (job.deleting || job.deletePending) {
    questionKey = ''
    $('reply').replaceChildren()
    $('waiting').hidden = $('shortcut').hidden = $('instruction').disabled = true
    $('chatbuttons').innerHTML = deleteControl(job)
    if (job.deletePending && !editor?.dirty()) editor?.clear()
    else editor?.visibility()
    return
  }
  const canStart =
    job.eligible && ['Paused', 'Review', 'Failed', 'NoChanges', 'Editing', 'Ineligible'].includes(job.phase) && !job.mr && !job.pushed
  const working = ['Running', 'Waiting', 'Retry', 'Queued'].includes(job.phase)
  const q = state.request
  $('waiting').hidden = !q && job.phase !== 'Waiting'
  $('waiting').textContent = $('waiting').hidden ? '' : waitingLabel()
  if (questionKey !== task + ':' + (q?.id || '')) {
    questionKey = task + ':' + (q?.id || '')
    $('reply').innerHTML = q
      ? `<div class="stack"><div class="wrap">${escape(q.text)}</div>
      ${q.url ? btn('approvalLink', '開啟授權頁面', 'ExternalLink') : ''}
      ${q.questions
        .map((item, i) => {
          const opts = item.type === 'boolean' ? ['true', 'false'] : item.options
          const options = opts.map((o) => `<option value="${escape(o)}">${escape(o)}</option>`).join('')
          const control =
            q.kind === 'mcp' && opts.length
              ? `<select id="answer${i}" ${item.type === 'array' ? 'multiple' : ''}><option disabled selected value="">請選擇</option>${options}</select>`
              : `<input id="answer${i}" autocomplete="off" type="${item.secret ? 'password' : ['number', 'integer'].includes(item.type) ? 'number' : 'text'}" list="choices${i}"><datalist id="choices${i}">${options}</datalist>`
          return `<label>${escape(item.text)}${control}</label>`
        })
        .join('')}
      ${
        q.kind === 'input'
          ? btn('answer', '回覆', 'Send', 'primary')
          : `<div class="end">${btn('reject', '拒絕', '', '')}${btn('approve', q.kind === 'permissions' ? '允許本回合' : '允許一次', 'Check', 'primary')}</div>`
      }</div>`
      : ''
  }
  $('chatbuttons').innerHTML = `${deleteControl(job)}<div class="actions">${working ? btn('stop', '中斷', 'Square', 'small') : ''}
  ${canStart && job.work && job.phase !== 'Editing' ? btn('edit', '接手', 'CodeXml', 'small') : ''}
  ${job.phase === 'Editing' && job.eligible ? terminalButton(job) + btn('capture', '建立審查', 'FileDiff', 'small') : ''}
  ${job.phase === 'Review' && job.eligible ? btn('changes', '變更 ' + (detail.review?.files.length || 0), 'FileDiff', 'small') + btn('preview', '發佈', 'GitPullRequest', 'small') : ''}
  ${job.phase === 'Uncertain' ? btn('reconcile', '核對 MR', 'RefreshCw', 'small', key) : ''}
  ${job.mr ? btn('link', '開啟 MR', 'ExternalLink', 'small', job.mr.url) : ''}
  ${job.phase === 'Running' ? btn('steer', '送出', 'Send', 'primary small') : canStart ? btn('resume', job.phase === 'Review' ? '要求修改' : '交給 Codex', 'Play', 'primary small') : ''}</div>`
  $('instruction').disabled = !canStart && job.phase !== 'Running'
  $('shortcut').hidden = $('instruction').disabled
  followChat()
  if (!job.work || job.cleanedAt) {
    editor?.clear()
    $('files').innerHTML = $('gitSummary').innerHTML = empty(
      job.cleanedAt ? '工作目錄已清理' : '尚無工作目錄', job.note, 'FolderGit2')
    return
  }
  if (!editor) {
    loadingEditor ??= import('./editor.js').then((m) =>
      m.create({ $, rpc, escape, btn, ico, toast, fail, followChat, terminalButton }))
    editor = await loadingEditor
    editor.theme(dark)
  }
  if (task === key && current?.work && !current.cleanedAt && !current.deleting && !current.deletePending) editor.sync(current, state.detail)
}
function terminalButton(job) {
  return job.terminal ? btn('closeTerm', '關閉終端', 'X', 'small') : btn('terminal', '終端', 'Terminal', 'small')
}
function message(e, scroll = true) {
  const el = $('messages')
  let node = el.lastElementChild
  if (e.kind === 'message' && node?.classList.contains('delta')) {
    node.textContent = e.text
    node.className = 'msg message'
  } else if (['delta', 'output'].includes(e.kind) && node?.classList.contains(e.kind))
    node.textContent = (node.textContent + e.text).slice(-50000)
  else {
    node = document.createElement('div')
    node.className = 'msg ' + e.kind
    node.textContent = (e.kind === 'command' ? '$ ' : '') + e.text
    el.append(node)
    if (el.childElementCount > 500) el.firstElementChild.remove()
  }
  if (scroll) followChat()
}
function modal(html) {
  $('modal').innerHTML = `<div class="stack">${html}<div class="bad wrap" id="dialogError"></div></div>`
  $('modal').showModal()
}
function dialogHead(title) {
  return `<div class="between"><h2>${escape(title)}</h2>${btn('dismiss', '', 'X', 'plain small', '', '關閉')}</div>`
}
async function taskOpen(v) {
  if (editor?.dirty() && studioKey !== v) throw new Error('請先儲存目前任務的變更。')
  const j = state.jobs.find((x) => x.key === v)
  if (j) {
    if (v === studioKey) await editor?.action('codex')
    key = v
    screen = 'studio'
    await refresh(true)
    return
  }
  const i = state.issues.find((x) => x.key === v)
  if (!i) return
  const p = project(i.projectId)
  const target = state.cfg.projects.find((x) => x.id === i.projectId)?.target || p.defaultBranch
  modal(`${dialogHead('手動派工')}<div><small>${escape(p.path)} #${i.iid}</small><h2 class="wrap">${escape(i.title)}</h2></div>
 <label>基底及 MR 目標分支<select id="target"><option>${escape(target)}</option></select></label>
 <label>補充需求<textarea id="prompt" rows="4" placeholder="可選填，例如需要特別測試的情境"></textarea></label>
 <div class="between">${btn('link', '在 GitLab 檢視', 'ExternalLink', 'plain', i.url)}${btn('start', '啟動 Codex', 'Play', 'primary', i.key)}</div>`)
  const select = $('target')
  const branches = await rpc('branches', { project: p.id })
  if (!select.isConnected) return
  select.replaceChildren(...branches.map((b) => new Option(b, b, false, b === target)))
}
async function exportTemplate() {
  if (editor.dirty()) throw new Error('請先儲存未完成的編輯。')
  const task = key
  const { items, revision } = await rpc('templateList')
  if (task !== key) return
  modal(`${dialogHead('從範本寫入專案')}
    <small>此操作會修改目前 Issue 的工作目錄。需要團隊共用時，請循 Git 審查流程送出。</small>
    <label>選擇範本<select id="tplTarget">${items.map(t=>`<option value="${escape(t.id)}">${escape(t.title)} · ${escape(t.name || 'WORKFLOW.md')} · ${t.builtIn?'內建':'自訂'}</option>`).join('')}</select></label>
    <div class="mono wrap" id="tplFile"></div><div id="tplDiff"></div>
    <div class="end"><button id="tplWrite" class="primary" disabled>確認寫入專案</button></div>`)
  const dialog = $('modal'), select = $('tplTarget'), write = $('tplWrite')
  let diff, current, serial = 0
  async function load() {
    const stamp = ++serial
    write.disabled = true
    diff?.dispose()
    $('dialogError').textContent = ''
    $('tplFile').textContent = ''
    const result = await rpc('templateExport',{key:task,id:select.value,revision})
    const {settingsEditor} = await import('./editor.js')
    if (stamp !== serial || !dialog.open || !select.isConnected) return
    current = result
    $('tplFile').textContent = current.file
    diff = settingsEditor($('tplDiff'),current.after,current.before,'workflow')
    write.disabled = current.after === current.before
  }
  dialog.addEventListener('close',()=>{ serial++; diff?.dispose() },{once:true})
  select.onchange = () => load().catch(fail)
  write.onclick = async () => {
    write.disabled = select.disabled = true
    try {
      if (editor.dirty() || key !== task) throw new Error('請儲存檔案並重新預覽。')
      const file = await rpc('templateWrite',{key:task,id:select.value,revision,version:current.version})
      dialog.close()
      if (task === key) await editor.action('templateWritten',file)
      toast('已寫入 '+file)
    } catch (e) { fail(e); select.disabled = false }
  }
  await load()
}

async function preview() {
  const j = current, r = state.detail.review
  const summary = await rpc('preview', { key: j.key })
  if (current?.key !== j.key || !r || r.sha !== summary.sha || state.detail?.review?.sha !== r.sha)
    throw new Error('審查已變更，請重新開啟發佈摘要。')
  const notices = (unchecked) => {
    const items = summary.notices.filter((item) => item.unchecked === unchecked)
    if (!items.length) return ''
    return `<details ${unchecked ? '' : 'open'}><summary class="${unchecked ? '' : 'warn'}">
      ${unchecked ? '未檢查編碼' : '請確認文字編碼與換行'}（${items.length}）</summary>
      <div class="mono wrap" style="max-height:120px;overflow:auto">${items.map((i) =>
        `<div>${escape(i.path)}　${escape(i.message)}</div>`).join('')}</div></details>`
  }
  modal(`${dialogHead('確認發佈草稿 MR')}<div class="wrap"><strong>${escape(j.path)} #${j.iid}</strong>
${escape(j.branch)} → ${escape(j.target)}
核准版本 <code>${escape(r.sha)}</code>
目標版本 <code>${escape(summary.head)}</code></div>
 <details open><summary>本次將推送全部 ${r.files.length} 個變更檔案</summary><div class="mono wrap" style="max-height:130px;overflow:auto">${escape(r.files.map((f) => f.type + '  ' + f.path).join('\n'))}</div></details>
 ${notices(false)}${notices(true)}
 ${summary.requiresConfirmation ? check('encodingConfirmed', '我已檢查上述文字編碼與換行異動', false) : ''}
 ${field('mrTitle', '草稿標題', j.title.slice(0, 248), 'text', 'maxlength="248"')}
 <label>說明與驗證結果<textarea id="mrDesc" rows="5">${escape(state.detail.testSummary || '尚未記錄測試結果，請人工確認。')}</textarea></label>
 <div class="end">${btn('dismiss', '取消')}${btn('publish', '核准並建立草稿 MR', 'GitPullRequest', 'primary', summary.approval)}</div>`)
  const confirmed = $('encodingConfirmed')
  const button = $('modal').querySelector('[data-act=publish]')
  button.dataset.key = j.key
  if (confirmed) {
    button.disabled = true
    confirmed.onchange = () => { button.disabled = !confirmed.checked }
  }
}
async function act(op, v, b) {
  if (screen === 'settings' && ['nav', 'switch', 'task', 'project'].includes(op) && !prefs?.leave()) return
  switch (op) {
    case 'left': {
      const field = screen === 'studio' ? 'studioCompact' : 'compact'
      changeLayout({ [field]: !layout[field] })
      $('top').querySelector('[data-act=left]').focus()
      return
    }
    case 'right':
      changeLayout({ rightHidden: !layout.rightHidden })
      $('top').querySelector('[data-act=right]').focus()
      return
    case 'side':
    case 'changes':
      changeLayout({ side: op === 'changes' ? 'git' : v, rightHidden: false })
      return
    case 'theme':
      theme(!dark)
      if ($('setup').hidden) {
        await rpc('theme', { dark })
        draw()
      } else b.innerHTML = ico(dark ? 'Sun' : 'Moon')
      return
    case 'quit':
      return rpc('quit')
    case 'back':
      setup(setupStep - 1)
      return
    case 'return':
      $('setup').hidden = true
      $('app').hidden = false
      await refresh(true)
      return
    case 'switch':
      profiles = await rpc('init')
      profile = profiles.find((p) => p.root === state.cfg.root)
      setupRoot = profile?.root || ''
      setup()
      return
    case 'reveal':
      $('token').type = $('token').type === 'password' ? 'text' : 'password'
      b.innerHTML = ico($('token').type === 'password' ? 'Eye' : 'EyeOff')
      return
    case 'pick': {
      const input = $(v)
      const path = await rpc('pick', { kind: v })
      if (path && input.isConnected) {
        input.value = path
        input.dispatchEvent(new Event('input', { bubbles: true }))
      }
      return
    }
    case 'checkCodex':
    case 'confirmCodex':
      await rpc(op)
      break
    case 'detectCodex':
      $('saveSettings').dispatchEvent(new Event('input'))
      return detectCodex()
    case 'labelRoutes':
      return prefs.openRoutes(Number(v))
    case 'choose':
      group = loginInfo.groups.find((g) => g.id === Number(v))
      projects = await rpc('group', { group: group.id })
      setup(2)
      return
    case 'toggleAll': {
      const checks = [...document.querySelectorAll('.pickProject')],
        value = checks.some((x) => !x.checked)
      checks.forEach((x) => (x.checked = value))
      return
    }
    case 'nav':
      screen = v
      if (v === 'issues' || v === 'dashboard') await filter()
      else await refresh(true)
      return
    case 'project':
      screen = 'issues'
      await filter('', v)
      return
    case 'page':
      await filter(state.search, state.scope, Number(v))
      return
    case 'dismiss':
      $('modal').close()
      return
    case 'link':
      await rpc('link', { url: v })
      return
    case 'folder':
      await rpc('folder', { key: v || key })
      return
    case 'task':
      await taskOpen(v)
      return
    case 'deleteJob': {
      if (studioKey === v && editor?.dirty()) throw new Error('請先儲存檔案或關閉分頁並放棄編輯。')
      const from = screen
      await rpc('deleteJob', { key: v })
      if ((screen === 'studio' && key === v) || (screen === 'worktrees' && from === screen)) screen = 'issues'
      clearDeletedTask(v)
      await refresh(true)
      toast('已刪除本機任務')
      return
    }
    case 'start':
      if (editor?.dirty() && studioKey !== v) throw new Error('請先儲存目前任務的變更。')
      await rpc('start', { key: v, prompt: $('prompt').value, target: $('target').value })
      $('modal').close()
      key = v
      screen = 'studio'
      break
    case 'resume':
    case 'steer': {
      const task = key
      const text = $('instruction').value
      if (!text.trim() && (op === 'steer' || current.phase === 'Review')) throw new Error('請輸入補充指示。')
      await rpc(op === 'resume' ? 'start' : 'steer', { text, prompt: text })
      if (task === key && $('instruction').value === text) $('instruction').value = ''
      break
    }
    case 'approvalLink':
      return rpc('approvalLink', { request: state.request.id })
    case 'answer':
    case 'approve':
    case 'reject': {
      const q = state.request,
        answers = {}
      if (op !== 'reject')
        q.questions.forEach((item, i) => {
          const field = $('answer' + i)
          const value = field.multiple
            ? JSON.stringify([...field.selectedOptions].filter((o) => o.value).map((o) => o.value))
            : field.value
          if (item.required && (!value.trim() || (field.multiple && value === '[]')))
            throw new Error('請完整填寫必填欄位。')
          answers[item.id] = value
        })
      await rpc('answer', { request: q.id, answers, accept: op === 'approve' })
      break
    }
    case 'exportTemplate':
      return exportTemplate()
    case 'preview':
      await preview()
      return
    case 'publish':
      if (await rpc('publish', { key: b.dataset.key, nonce: v, title: $('mrTitle').value, description: $('mrDesc').value,
        encodingConfirmed: $('encodingConfirmed')?.checked === true })) {
        $('modal').close()
        toast('已建立草稿 MR')
        try { await refresh() }
        catch (error) { toast('草稿 MR 已建立，但畫面更新失敗：' + (error?.message || String(error))) }
        return
      }
      $('modal').close()
      break
    case 'reconcile':
    case 'restore':
      await rpc(op, { key: v })
      break
    case 'scan':
      await rpc(op)
      toast('掃描完成')
      break
    case 'clean':
    case 'cleanSelected':
    case 'cleanAll': {
      let keys = [v]
      if (op === 'cleanAll') keys = state.jobs.filter((j) => j.inspection?.safe && !j.blocked).map((j) => j.key)
      if (op === 'cleanSelected') keys = [...document.querySelectorAll('.cleanItem:checked')].map((c) => c.value)
      if (!keys.length) throw new Error('請先掃描或選擇可清理的項目。')
      const errors = await rpc('clean', { keys })
      if (errors.length) toast(errors.join('\n'))
      break
    }
    case 'sync':
    case 'stop':
    case 'edit':
    case 'terminal':
    case 'closeTerm':
      await rpc(op)
      break
    case 'capture': {
      const task = key
      await rpc(op)
      if (screen === 'studio' && task === key) changeLayout({ side: 'git', rightHidden: false })
      break
    }
    case 'feedback':
      editor?.feedback()
      return
    default:
      await editor?.action(op, v)
      return
  }
  await refresh()
}
document.addEventListener('click', async (e) => {
  const b = e.target.closest('[data-act]')
  if (!b || b.disabled || b.dataset.busy || (b.dataset.act === 'deleteJob' && e.detail > 1)) return
  b.dataset.busy = 'true'
  try {
    await act(b.dataset.act, b.dataset.val, b)
  } catch (err) {
    fail(err)
    if (workspace && $('setup').hidden) {
      try { await refresh() }
      catch (refreshError) { if (b.dataset.act !== 'publish') fail(refreshError) }
    }
  } finally {
    delete b.dataset.busy
  }
})
document.addEventListener('keydown', (e) => {
  if (screen !== 'studio' || $('studio').inert || !$('setup').hidden || $('modal').open) return
  if (e.target.matches('[role=tab]') && ['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) {
    e.preventDefault()
    const list = e.target.closest('[role=tablist]')
    const tabs = [...list.querySelectorAll('[role=tab]')]
    const offset = e.key === 'ArrowLeft' ? -1 : 1
    const index = e.key === 'Home' ? 0 : e.key === 'End' ? tabs.length - 1 :
      (tabs.indexOf(e.target) + offset + tabs.length) % tabs.length
    tabs[index].click()
    list.querySelector('[aria-selected=true]')?.focus()
  }
  if (!e.ctrlKey) return
  if (e.key.toLowerCase() === 's') {
    e.preventDefault()
    editor?.action('save').catch(fail)
  }
  if (e.key === 'Enter' && e.target === $('instruction')) document.querySelector('#chatbuttons .primary')?.click()
})
async function init() {
  profiles = await rpc('init')
  profile = profiles[0]
  setupRoot = profile?.root || ''
  theme(profile?.dark ?? true)
  setup()
}
init()

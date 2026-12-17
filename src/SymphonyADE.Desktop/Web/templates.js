import './templates.css'

const hooks = { after_create: '建立後', before_run: '執行前', after_run: '執行後', before_remove: '清理前' }
const variables = ['identifier','title','description','labels','id','iid','project_id','state','url','assignees','created_at','updated_at','blocked_by','priority','branch_name','assignee_id','dispatchable','native_ref']
const emptyRule = () => ({ label: '', workflow: '', skills: [], enabled: true })
const simulationLabels = label => [...new Set(['symphony:ready', label])].join('\n')

export function templateStudio({ $, rpc, esc, ico, state, toast, fail, library, scope, routes }) {
  const root = $('templateStudio')
  let tab = routes ? 'routes' : 'workflow', draft, route, editor, catalog, raw = false, dirty = false, busy = false, timer, sequence = 0
  const option = (v, label, selected) => `<option value="${esc(v)}" ${v === selected ? 'selected' : ''}>${esc(label)}</option>`
  const button = (op, label, icon = '', cls = '', value = '') =>
    `<button type="button" data-tpl="${op}" data-value="${esc(value)}" class="${cls}">${icon ? ico(icon) : ''}${label}</button>`
  const list = kind => library.items.filter(t => t.kind === kind)
  const item = id => library.items.find(t => t.id === id)
  const send = (action, args) => rpc(action, { ...args, revision: library.revision })
  function mark(next) {
    if (dirty !== next) rpc('configurationDirty', { dirty: next }).catch(fail)
    dirty = next
    if ($('tplStatus')) $('tplStatus').textContent = next ? '尚未儲存' : ''
  }
  const canLeave = () => !busy && (!dirty || confirm('放棄未儲存的範本或規則變更？'))
  function dispose() {
    clearTimeout(timer)
    sequence++
    catalog = null
    editor?.dispose()
    editor = null
    if (dirty) mark(false)
  }
  function resetRoute() {
    catalog = null
    route = structuredClone(library.routes.find(x => x.project === scope) || { project: scope, default: null, rules: [] })
  }
  function previewInputs() {
    return `<div class="tplLine"><label>模擬標籤（每行一個）<textarea rows="2" id="tplLabels">symphony:ready</textarea></label>
      <label>執行次數<select id="tplAttempt"><option value="0">首次執行</option><option value="1">第一次重試</option></select></label>
      ${button('preview', '更新預覽', 'RefreshCw')}</div>`
  }
  function previewArea() {
    return `<div class="stack"><div id="tplMessages" role="status" class="wrap"></div>
      <div id="tplLayers"></div><pre id="tplPreview" class="mono box pad"></pre></div>`
  }
  function libraryPage() {
    return `<div class="prefIntro"><div><h2>${tab === 'workflow' ? 'WORKFLOW.md' : 'Skills'} 範本庫</h2>
      <small>供這個工作區重複使用。儲存範本後，到「派工規則」指定使用時機。</small></div>
      ${button('new','空白範本','FilePlus2','primary')}</div>
      <div class="tplLine"><input type="search" id="tplSearch" placeholder="搜尋標題或技能名稱" aria-label="搜尋範本"></div>
      ${[false, true].map(builtIn => {
        const items = list(tab).filter(t => t.builtIn === builtIn)
        return `<div class="prefIntro"><h3>${builtIn ? '內建範本' : '我的範本'} · ${items.length}</h3></div>
          ${!items.length ? '<small>從空白開始，或複製下方的內建範本。</small>' : `<div class="prefGroup">${items.map(t =>
            `<div class="tplItem" data-search="${esc(t.title + ' ' + t.name)}">
              <div><b>${esc(t.title)}</b> <small>${esc(t.name || 'WORKFLOW.md')} · v${t.version}</small>
              <div class="trim">${esc(t.text.split('\n').find(x => t.name ? x.startsWith('description:') : x && !x.startsWith('---') && !x.startsWith(' ') && !x.endsWith(':') && !x.includes('{{') && !x.includes('{%'))?.replace(/^description:\s*/, ''))}</div></div>
              <div class="row">${button('edit',builtIn ? '檢視' : '編輯','CodeXml','small',t.id)}
                ${button('copy','複製','FilePlus2','small',t.id)}
                ${builtIn ? '' : button('remove','刪除','Trash2','plain small',t.id)}</div>
            </div>`).join('')}</div>`}`
      }).join('')}`
  }
  function formFields() {
    const f = draft.fields
    const disabled = f.advanced ? 'disabled' : ''
    const isSkill = tab === 'skill'
    return `${f.advanced ? '<small class="warn">這份標頭含額外設定或註解，請以原始碼編輯標頭，表單只修改正文。</small>' : ''}
      ${isSkill ? `<label>技能名稱<input id="tplName" ${disabled} value="${esc(f.name)}" placeholder="例如 verify-tests"></label>
        <label>說明與適用情境<textarea id="tplDescription" rows="2" maxlength="1024" ${disabled}>${esc(f.description)}</textarea></label>` :
        `<label><input type="checkbox" id="tplGitLab" ${disabled} ${f.gitLab ? 'checked' : ''}> 在輸出中加入 GitLab 派工條件（opened、closed、symphony:ready）</label>
         <div class="tplLine"><label>最大回合數<input id="tplTurns" type="number" min="1" placeholder="20" ${disabled} value="${f.turns ?? ''}"></label>
         <label>腳本逾時（毫秒）<input id="tplTime" type="number" min="1" placeholder="60000" ${disabled} value="${f.timeoutMs ?? ''}"></label></div>
         <div class="tplLine"><select id="tplVar" aria-label="Liquid 變數">${[...variables.map(v=>'issue.'+v),'attempt'].map(x=>option(x,x)).join('')}</select>
         ${button('insert','插入變數','','small')}
         <select id="tplSkill" aria-label="技能引用">${list('skill').map(t=>option(t.name, '$'+t.name)).join('')}</select>
         ${button('mention','插入技能名稱','','small')}</div>`}
      <label>${isSkill ? '操作步驟、限制與驗證要求（Markdown）' : '任務提示詞（Liquid）'}
      <textarea rows="10" class="mono" id="tplBody">${esc(f.body)}</textarea></label>
      ${isSkill ? '' : `<details><summary>PowerShell Hooks · 離線沙箱</summary>
       <div class="stack">${Object.entries(hooks).map(([key, label])=>`<label>${label} · ${key}<textarea rows="3" class="mono" id="tpl-${key}" ${disabled}>${esc(f.hooks?.[key])}</textarea></label>`).join('')}</div></details>`}`
  }
  function documentPage() {
    const read = draft.builtIn
    return `<div class="prefIntro">${button('back','返回範本庫','ArrowLeft','plain')}
      <div class="row"><small id="tplStatus">${dirty ? '尚未儲存' : ''}</small>
      ${read ? button('copy','複製為自訂範本','FilePlus2','primary',draft.id) : button('save','儲存範本','Save','primary')}</div></div>
      <section class="box pad stack">
       <div class="between"><b>${tab === 'skill' ? 'SKILL.md' : 'WORKFLOW.md'} · ${read ? '內建唯讀' : '自訂範本'}</b>
       ${read ? '' : button('toggle',raw ? '表單' : 'Markdown / YAML','CodeXml','small')}</div>
       <label>範本標題<input id="tplTitle" maxlength="100" value="${esc(draft.title)}" ${read ? 'readonly' : ''}></label>
       ${read ? `<pre class="mono">${esc(draft.text)}</pre>` : raw ? '<div id="prefEditor" class="box"></div>' : formFields()}
       <small>${tab === 'workflow' ? '桌面執行 agent.max_turns、hooks 與提示詞。tracker、polling、workspace、codex 和其餘欄位保留於輸出。技能名稱只是文字引用，自動載入請在派工規則綁定。' : '技能指引不會執行 Liquid。本機技能只提供文字，不會安裝指令或額外授權。'}</small>
      </section>
      <div class="prefIntro"><h3>${tab === 'skill' ? 'SKILL.md 輸出' : '提示詞預覽'}</h3><small>僅驗證內容，不執行腳本。</small></div>
      ${tab === 'workflow' ? previewInputs() : ''}${previewArea()}`
  }
  function readDocument() {
    if (draft.builtIn) return { kind: tab, text: draft.text }
    draft.title = $('tplTitle').value
    if (raw) return { kind: tab, text: editor.value() }
    const fields = { body: $('tplBody').value }
    if (tab === 'skill') Object.assign(fields, { name: $('tplName').value, description: $('tplDescription').value })
    else {
      if (!$('tplTurns').checkValidity() || !$('tplTime').checkValidity()) throw new Error('請輸入正整數。')
      fields.gitLab = $('tplGitLab').checked
      fields.turns = $('tplTurns').valueAsNumber
      fields.timeoutMs = $('tplTime').valueAsNumber
      fields.hooks = Object.fromEntries(Object.keys(hooks).map(k=>[k, $('tpl-'+k).value]).filter(([,v])=>v.trim()))
    }
    return { kind: tab, fields, original: draft.fields.advanced ? draft.text : null }
  }

  function labelHint(input) {
    const label = input.value.trim()
    const hint = input.closest('[data-rule]').querySelector('[data-label-hint]')
    hint.textContent = label === 'symphony:ready' ? '所有可派工的 Issue 都有此標籤。啟用此規則後，排在後面的規則將無法生效。'
      : label && catalog?.names && !catalog.names.includes(label) ? 'GitLab 清單中沒有此名稱，請確認大小寫或標籤是否已更名。' : ''
    hint.hidden = !hint.textContent
  }
  function showLabels() {
    const { names, loading, error } = catalog
    const picker = $('tplNewLabel'), current = picker.value
    const options = (names || []).map(name => option(name, name, current)).join('')
    picker.innerHTML = option('', '選取 GitLab 標籤，或新增後手動輸入', current) + options
    picker.disabled = !names?.length
    $('tplSuggestions').innerHTML = options
    root.querySelector('[data-tpl=reloadLabels]').disabled = loading
    const status = $('tplLabelStatus')
    status.className = error ? 'warn wrap' : 'wrap'
    status.textContent = loading ? '正在讀取 GitLab 標籤…'
      : error ? error + (names?.length ? ' 已保留上次的清單。' : ' 仍可手動輸入標籤。')
      : names.length ? `已讀取 ${names.length} 個專案及群組標籤。`
      : 'GitLab 目前沒有可用標籤。建立後請重新整理，或先手動輸入名稱。'
    root.querySelectorAll('[data-label]').forEach(labelHint)
  }
  async function loadLabels() {
    const request = { names: catalog?.names, loading: true }
    catalog = request
    showLabels()
    try {
      request.names = await rpc('templateLabels', { project: scope })
    } catch (error) {
      request.error = '無法讀取 GitLab 標籤。' + error.message
    }
    // A project switch or a closed editor invalidates the outstanding request.
    if (request !== catalog || !root.isConnected) return
    request.loading = false
    showLabels()
  }
  function ruleRow(r, i) {
    const def = i < 0
    return `<section class="box pad stack" data-rule="${i}">
      <div class="tplLine">${def ? '' : `<label>${i+1}. GitLab 標籤<input data-label value="${esc(r.label)}" list="tplSuggestions" placeholder="選取或輸入完整名稱"></label>`}
       <label>${def ? '預設工作流程' : '工作流程'}<select data-flow>
        ${option('', def ? scope ? '繼承工作區' : '沿用專案檔或內建提示' : '選取範本',r.workflow)}
        ${list('workflow').map(t=>option(t.id,t.title+(t.builtIn?' · 內建':''),r.workflow)).join('')}
       </select></label>
       ${def ? '' : `<label><input type="checkbox" data-enabled ${r.enabled?'checked':''}> 啟用</label>
       <div class="row">${button('simulate','預覽','','small',i)}${button('up','上移','','small',i)}${button('down','下移','','small',i)}${button('drop','移除','Trash2','plain small',i)}</div>`}
      </div>
      ${def ? '' : '<small class="warn" data-label-hint hidden></small>'}
      <details ${r.skills.length ? 'open':''}><summary>隨任務載入的 Skills</summary>
        <div class="tplPicks">${list('skill').map(t=>`<label><input type="checkbox" data-skill value="${esc(t.id)}" ${r.skills.includes(t.id)?'checked':''}> ${esc(t.title)} · ${esc(t.name)}</label>`).join('')}</div>
        <div class="tplLine">${[['project','專案 .agents/skills'],['installed','Codex 已安裝']].map(([prefix,label])=>
          `<label>${label}<input data-from="${prefix}" value="${esc(r.skills.filter(x=>x.startsWith(prefix+':')).map(x=>x.slice(prefix.length+1)).join(', '))}" placeholder="技能名稱，以逗號分隔"></label>`).join('')}</div>
      </details></section>`
  }
  function readRoute() {
    const rows = [...root.querySelectorAll('[data-rule]')].map(el=>({
      label: el.querySelector('[data-label]')?.value.trim() || '',
      workflow: el.querySelector('[data-flow]').value,
      enabled: el.querySelector('[data-enabled]')?.checked ?? true,
      skills: [...el.querySelectorAll('[data-skill]:checked')].map(x=>x.value)
        .concat([...el.querySelectorAll('[data-from]')].flatMap(input => input.value.split(',').map(x=>x.trim()).filter(Boolean).map(name=>input.dataset.from+':'+name)))
    }))
    const def = rows.shift()
    return { project: scope, default: def.workflow || def.skills.length ? def : null, rules: rows }
  }
  function routesPage() {
    const jobs = state.jobs.filter(j=>j.eligible && j.work && !j.cleanedAt && String(j.key).startsWith(scope+':'))
    return `<div class="prefBar"><label>設定範圍<select id="tplScope">${option(0, '整個工作區', scope)}
      ${state.cfg.projects.map(p=>option(p.id,state.projects.find(x=>x.id===p.id)?.path || '專案 '+p.id,scope)).join('')}</select></label>
      <span class="grow"></span><small id="tplStatus">${dirty?'尚未儲存':''}</small>${button('save','儲存規則','Save','primary')}</div>
      <div class="prefIntro"><div><h2>自動套用工作流程</h2>
      <small>手動與自動派工皆適用。已有 WORKFLOW.md 時只附加指引與技能，否則套用完整範本。原始檔保持不變。</small></div></div>
      ${ruleRow(route.default || emptyRule(),-1)}
      ${scope ? `<div class="prefIntro"><div><h3>GitLab 標籤規則</h3>
        <small>在 GitLab 管理標籤，在這裡指定工作流程與 Skills。由上而下比對，區分大小寫，只套用第一條符合的規則。</small></div>
        ${button('reloadLabels','重新整理標籤','RefreshCw','small')}</div>
        <div class="row tplAddRule"><select id="tplNewLabel" aria-label="新增規則的 GitLab 標籤"></select>
        ${button('add','新增規則','FilePlus2')}</div>
        <small id="tplLabelStatus" role="status"></small>
        <datalist id="tplSuggestions"></datalist>
        <div class="stack">${route.rules.map(ruleRow).join('')}</div>` : '<p><small>選取個別專案後可設定 GitLab 標籤規則。</small></p>'}
      <div class="prefIntro"><h3>生效內容預覽</h3><small>實際派工仍需 Issue 開啟、指派給本人並有 symphony:ready。預覽不執行 Hooks。</small></div>
      <label>工作流程基準<select id="tplBase"><option value="">模擬沒有 WORKFLOW.md</option>${jobs.map(j=>option(j.key,'Issue #'+j.iid+' · '+j.target+' · '+j.title)).join('')}</select></label>
      ${previewInputs()}${previewArea()}`
  }
  const sample = () => ({
    labels: ($('tplLabels')?.value || '').split('\n').map(x=>x.trim()).filter(Boolean),
    attempt: Number($('tplAttempt')?.value || 0)
  })
  async function preview() {
    const stamp = ++sequence
    if (!$('tplMessages')) return
    try {
      const result = tab === 'routes'
        ? await send('templatePreview',{route:readRoute(),key:$('tplBase').value,...sample()})
        : await rpc('templateDocument',{...readDocument(),...sample()})
      if (stamp !== sequence) return
      if (result.problem) throw new Error(result.problem)
      $('tplMessages').className = 'good wrap'
      $('tplMessages').textContent = result.source ? `${result.source} · ${result.turns} 回合 · ${result.timeoutMs} 毫秒` : '格式檢查通過'
      $('tplPreview').textContent = result.preview ?? result.text
      const data = tab === 'routes'
        ? [['專案提示詞',result.repositoryText],['選定範本',result.template],['工作區覆寫',result.workspace],['專案覆寫',result.project],['生效 Hooks',Object.entries(result.hooks || {}).map(([k,v])=>k+'\n'+v).join('\n')]]
        : tab === 'workflow' ? [['WORKFLOW.md 輸出',result.text]] : []
      $('tplLayers').innerHTML = data.filter(([,v])=>v).map(([k,v])=>`<details><summary>${k}</summary><pre class="mono">${esc(v)}</pre></details>`).join('')
    } catch (err) {
      if (stamp !== sequence) return
      $('tplMessages').className = 'bad wrap'
      $('tplMessages').textContent = err.message
      $('tplLayers').replaceChildren()
      $('tplPreview').textContent = ''
    }
  }
  function schedule(changed = true) {
    if (changed) mark(true)
    clearTimeout(timer)
    sequence++
    timer = setTimeout(preview, 320)
  }
  async function render() {
    const labels = $('tplLabels')?.value, attempt = $('tplAttempt')?.value, base = $('tplBase')?.value
    clearTimeout(timer)
    sequence++
    editor?.dispose()
    editor = null
    root.innerHTML = `<div class="prefIntro"><div class="row">${[['workflow','工作流程範本'],['skill','Skills'],['routes','派工規則']].map(([k,v])=>button('tab',v,null,tab===k?'selected':'plain',k)).join('')}</div></div>
      <div id="tplError" class="bad wrap" role="alert"></div>
      ${tab==='routes'?routesPage():draft?documentPage():libraryPage()}`
    if (labels != null && $('tplLabels')) {
      $('tplLabels').value = labels
      $('tplAttempt').value = attempt
      if (base && [...($('tplBase')?.options || [])].some(o => o.value === base)) $('tplBase').value = base
    }
    if (tab === 'routes' && scope) {
      if (catalog) showLabels()
      else loadLabels()
    }
    if ($('prefEditor')) {
      const { settingsEditor } = await import('./editor.js')
      if (!root.isConnected) return
      editor = settingsEditor($('prefEditor'), draft.text, null, 'workflow', () => schedule())
    }
    if (draft || tab==='routes') await preview()
  }
  async function perform(op, value) {
    if (busy) return
    if (op === 'reloadLabels') return loadLabels()
    if (['tab','back','copy','edit','new'].includes(op) && !canLeave()) return
    busy = true
    root.inert = true
    $('tplError').textContent = ''
    try {
      if (op === 'tab' || op === 'back') {
        if (value) tab = value
        mark(false)
        draft = null
        resetRoute()
      } else if (['new','copy','edit'].includes(op)) {
        const original = item(value)
        raw = false
        draft = original ? {...original} : { id:'', title:'', text:'', fields: {body:'', hooks:{}, name:'', description:'', gitLab:true} }
        if (original) draft.fields = (await rpc('templateDocument',{kind:tab,text:original.text})).fields
        if (op==='copy') Object.assign(draft,{id:'',title:draft.title+' 複本',builtIn:false})
        mark(op==='copy')
      } else if (op==='toggle') {
        if (raw) {
          const text = editor.value()
          const fields = (await rpc('templateDocument',{kind:tab,text})).fields
          Object.assign(draft,{text,fields,title:$('tplTitle').value})
        } else draft.text = (await rpc('templateDocument',{...readDocument(),generateOnly:true})).text
        raw = !raw
      } else if (op==='insert' || op==='mention') {
        const body = $('tplBody')
        body.setRangeText(op==='insert' ? '{{ '+$('tplVar').value+' }}' : '$'+$('tplSkill').value, body.selectionStart, body.selectionEnd,'end')
        schedule()
        return
      } else if (op==='save') {
        let saved
        if (tab==='routes') {
          route = readRoute()
          saved = await send('templateRoutes',{route})
        } else {
          if (!draft || draft.builtIn) return
          const result = await rpc('templateDocument', {...readDocument(), ...sample()})
          if (result.problem) throw new Error(result.problem)
          saved = await send('templateSave',{id:draft.id,title:draft.title,text:result.text,kind:tab})
        }
        if (!saved) return
        library = saved
        draft = null
        mark(false)
        toast(tab==='routes'?'已儲存規則，下次派工套用':'範本已儲存')
      } else if (op==='remove') {
        if (!confirm('刪除「'+item(value).title+'」？')) return
        library = await send('templateDelete',{id:value})
      } else if (op==='simulate') {
        const label = readRoute().rules[Number(value)].label
        if (!label) throw new Error('請先選取或輸入標籤。')
        $('tplLabels').value = simulationLabels(label)
        await preview()
        $('tplLabels').scrollIntoView({block:'center'})
        return
      } else if (op==='preview') { await preview(); return }
      else if (op==='scope') {
        if (dirty && !confirm('放棄未儲存的規則並切換範圍？')) { $('tplScope').value = scope; return }
        scope = Number(value)
        resetRoute()
        $('tplLabels').value = 'symphony:ready'
        mark(false)
      } else {
        route = readRoute()
        const rows = route.rules, i = Number(value)
        if (op==='add') {
          const label = $('tplNewLabel').value
          if (label && rows.some(r => r.enabled && r.label === label)) throw new Error('此標籤已有啟用中的規則，請編輯原有規則。')
          rows.push({ ...emptyRule(), label })
          if (label) $('tplLabels').value = simulationLabels(label)
        }
        if (op==='drop') rows.splice(i,1)
        if (op==='up' && i>0) rows.splice(i-1,0,...rows.splice(i,1))
        if (op==='down' && i<rows.length-1) rows.splice(i+1,0,...rows.splice(i,1))
        mark(true)
      }
      await render()
      if (op === 'add') root.querySelector('[data-rule]:last-child [data-flow]')?.scrollIntoView({block:'center'})
    } catch (err) {
      $('tplError').textContent = err.message
      $('tplError').scrollIntoView({block:'nearest'})
    } finally { busy=false; root.inert=false }
  }
  root.onclick = e => {
    const b = e.target.closest('[data-tpl]')
    if (b) perform(b.dataset.tpl,b.dataset.value)
  }
  root.onchange = e => { if (e.target.id==='tplScope') perform('scope',e.target.value) }
  root.oninput = e => {
    const el = e.target
    if (el.id==='tplSearch') {
      for (const row of root.querySelectorAll('[data-search]')) row.hidden = !row.dataset.search.toLowerCase().includes(el.value.toLowerCase())
    } else if (!['tplScope','tplVar','tplSkill','tplNewLabel'].includes(el.id) && !el.closest('#prefEditor')) {
      if (el.matches('[data-label]')) labelHint(el)
      schedule(!['tplLabels','tplBase','tplAttempt'].includes(el.id))
    }
  }
  resetRoute()
  render().catch(fail)
  return { dispose, canLeave, save:()=>perform('save') }
}

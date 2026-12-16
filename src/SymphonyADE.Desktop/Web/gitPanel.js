// Only one read per view can be in flight. A changed target invalidates the previous response.
function poll(read, apply, error) {
  let target, timer, busy = false, version = 0
  async function run() {
    if (!target || busy) return
    busy = true
    const stamp = version
    try {
      const data = await read(target)
      if (stamp === version) apply(data, target)
    } catch (err) {
      if (stamp === version) error(err, target)
    } finally {
      busy = false
      if (stamp !== version) run()
      else timer = setTimeout(run, 5000)
    }
  }
  return (next, force) => {
    if (target === next && !force) return
    target = next
    version++
    clearTimeout(timer)
    run()
  }
}

export function gitPanel({ $, rpc, btn, ico, escape }, active, updateDiff) {
  let job, summary = '', changes = ''
  const labels = { A: '新增', M: '修改', D: '刪除', '?': '未追蹤', U: '衝突', T: '類型變更' }
  function rows(files, action) {
    return files.map(({ path, type }) => {
      const label = labels[type] || type
      const tone = type === 'D' ? 'bad' : type === 'A' || type === '?' ? 'good' : 'warn'
      return `<button class="gitFile plain" data-act="${action}" data-val="${escape(path)}"
        title="${escape(label + ' · ' + path)}">
        <b class="mono ${tone}">${escape(type)}</b><span class="trim">${escape(path)}</span></button>`
    }).join('')
  }
  const status = poll(
    (key) => rpc('gitStatus', { key }),
    (files) => {
      const next = JSON.stringify(files)
      if (next === changes) return
      changes = next
      $('gitChanges').innerHTML = `<h3>工作目錄變更 <span>${files.length}</span></h3>` +
        (rows(files, 'working') || '<p>工作目錄沒有變更</p>')
    },
    (err) => {
      changes = ''
      $('gitChanges').innerHTML = `<p class="warn wrap">${escape(err.message)}</p>`
    },
  )
  const working = poll(
    (file) => rpc('workingDiff', { key: job.key, file: file.path,
      originalEncoding: file.originalEncoding, modifiedEncoding: file.modifiedEncoding }),
    (data, file) => updateDiff(file, data),
    (err, file) => updateDiff(file, null, err.message),
  )
  function visibility(force = false) {
    const visible = job?.eligible && !document.hidden && !$('studio').inert && $('studio').getClientRects().length
    const file = active()
    status(visible && !$('inspector').hidden && !$('git').hidden ? job.key : null, force)
    working(visible && file?.kind === 'working' ? file : null, force)
  }
  document.addEventListener('visibilitychange', () => visibility())
  function sync(current, detail) {
    if (!current.eligible || !job?.eligible) {
      changes = ''
      $('gitChanges').textContent = current.eligible ? '' : '請重新同步後查看工作目錄變更。'
    }
    job = current
    const review = job.phase === 'Review' && detail.review
    const stamp = JSON.stringify([job.key, job.branch, job.target, job.mr, review?.sha, detail.testSummary, job.phase])
    if (stamp !== summary) {
      summary = stamp
      $('gitHead').innerHTML = `<div class="between paneTitle">Git 資訊
        ${btn('gitRefresh', '', 'RefreshCw', 'plain small', '', '更新 Git 資訊')}</div>`
      $('gitSummary').innerHTML = `<div class="branches">
          <div title="目前分支">${ico('GitBranch')}<span>${escape(job.branch)}</span></div>
          <div title="目標分支">${ico('ArrowRight')}<span>${escape(job.target)}</span></div>
        </div>
        ${job.mr ? btn('link', 'MR !' + job.mr.iid + ' · ' + job.mr.state, 'ExternalLink', 'small', job.mr.url) : ''}
        ${job.phase === 'Uncertain' ? btn('reconcile', '核對 MR', 'RefreshCw', 'small', job.key) : ''}
        ${review ? `<section class="reviewFiles">
          <h3>審查版本 <span>${review.files.length}</span>
            <code title="${escape(review.sha)}">${escape(review.sha.slice(0, 8))}</code></h3>
          ${rows(review.files, 'diff')}
          ${detail.testSummary ? `<details><summary>測試摘要</summary><p class="wrap">${escape(detail.testSummary)}</p></details>` : ''}
          ${btn('preview', '發佈摘要', 'GitPullRequest', 'small')}
        </section>` : ''}`
    }
    visibility()
  }
  function clear() {
    job = null
    summary = changes = ''
    for (const id of ['gitHead', 'gitSummary', 'gitChanges']) $(id).replaceChildren()
    visibility()
  }
  return { sync, visibility, clear }
}

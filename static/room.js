(() => {
  'use strict';
  const config = document.getElementById('room-config');
  const csrf = document.querySelector('#csrf-holder input')?.value;
  const initial = JSON.parse(document.getElementById('initial-state').textContent);
  let state = initial, version = -1, busy = new Set(), composing = false, pendingRender = null, selectedScoreQuestionId = null;
  const node = (tag, text, cls) => { const el = document.createElement(tag); if (text !== undefined && text !== null) el.textContent = String(text); if (cls) el.className = cls; return el; };
  const label = q => `${q.kind_label || '單題'} · 第 ${q.number} 題`;
  const statusText = s => ({pending: '尚未作答', submitted: '已作答', correct: '完全正確', incorrect: '有答錯', unanswered: '未作答'}[s] || '');
  const table = (rows, children) => {
    const wrap = node('div', null, 'table-wrap'), table = node('table'), head = node('tr');
    (children ? ['組別', ...children.map(c => `回答 (${c.sub_position})`), '正確性', '速度順位', '提交時間（UTC）'] : ['組別', '回答', '正確性', '速度順位', '提交時間（UTC）']).forEach(x => head.append(node('th', x)));
    table.append(node('thead')); table.firstChild.append(head); const body = node('tbody');
    rows.forEach(row => { const tr = node('tr'); tr.append(node('td', row.group));
      if (children) children.forEach(c => { const cell = node('td', null, 'prewrap'); const a = row.answers?.[String(c.id)]; cell.append(node('span', row.submitted ? (a?.answer || '') : '未作答')); if (row.submitted && a) cell.append(node('span', a.correct ? ' O 正確' : ' X 錯誤', a.correct ? 'answer-correctness' : 'answer-wrong')); tr.append(cell); });
      else { const cell = node('td', null, 'prewrap'); cell.append(node('span', row.submitted ? row.answer : '未作答')); if (row.submitted) cell.append(node('span', row.correct ? ' O 正確' : ' X 錯誤', row.correct ? 'answer-correctness' : 'answer-wrong')); tr.append(cell); }
      const correct = children ? (row.submitted ? `${row.correct_count}/${row.total_count}` : '—') : (row.submitted ? (row.correctness || (row.correct ? 'O 正確' : 'X 錯誤')) : '—');
      tr.append(node('td', correct), node('td', row.rank == null ? '—' : `第 ${row.rank} 名`), node('td', row.time || '—')); body.append(tr); });
    table.append(body); wrap.append(table); return wrap;
  };
  const scoreTable = rows => {
    const wrap = node('div', null, 'table-wrap'), tbl = node('table'), head = node('tr');
    ['排名', '組別', '正確性', '速度順位', '積分'].forEach(x => head.append(node('th', x)));
    const thead = node('thead'); thead.append(head); tbl.append(thead);
    const body = node('tbody'); rows.forEach(row => {
      const tr = node('tr');
      const correct = row.correctness || (row.submitted ? (row.correct ? 'O 正確' : 'X 錯誤') : '未作答');
      tr.append(node('td', row.scoring_rank == null ? '—' : `第 ${row.scoring_rank} 名`), node('td', row.group), node('td', correct, row.correct === false ? 'answer-wrong' : 'answer-correctness'), node('td', row.rank == null ? '—' : `第 ${row.rank} 名`), node('td', `${row.score || 0} 分`)); body.append(tr);
    });
    tbl.append(body); wrap.append(tbl); return wrap;
  };
  const totalTable = rows => {
    const wrap = node('div', null, 'table-wrap'), tbl = node('table'), head = node('tr');
    ['排名', '組別', '總積分'].forEach(x => head.append(node('th', x)));
    const thead = node('thead'); thead.append(head); tbl.append(thead);
    const body = node('tbody'); rows.forEach(row => { const tr = node('tr'); tr.append(node('td', `第 ${row.rank} 名`), node('td', row.group), node('td', `${row.total_score} 分`)); body.append(tr); });
    tbl.append(body); wrap.append(tbl); return wrap;
  };
  function renderScoreboard() {
    const box = document.getElementById('scoreboard');
    const published = state.questions.filter(q => q.state === 'REVEALED' || q.state === 'NOT_RUN');
    if (!published.length) { box.hidden = true; box.replaceChildren(); return; }
    box.hidden = false; box.replaceChildren();
    const title = node('div', null, 'section-title'); title.append(node('h2', '積分排行榜'));
    const help = node('button', '?', 'tooltip-trigger'); help.type = 'button'; help.setAttribute('aria-label', '查看計分方式'); help.title = state.scoring_tooltip || ''; title.append(help); box.append(title);
    box.append(node('h3', '活動總積分排行榜')); box.append(totalTable(state.total_leaderboard || []));
    const chooser = node('div', null, 'score-question-picker'); chooser.append(node('strong', '各題積分排行榜'));
    const selected = published.find(q => String(q.group_id) === String(selectedScoreQuestionId)) || published[0];
    selectedScoreQuestionId = selected.group_id;
    const detail = node('div', null, 'score-question-detail');
    published.forEach(q => { const button = node('button', q.number, 'quiet score-question-button'); button.type = 'button'; button.title = `查看第 ${q.number} 題排行榜`; if (String(q.group_id) === String(selected.group_id)) button.classList.add('active'); button.addEventListener('click', () => { selectedScoreQuestionId = q.group_id; [...chooser.querySelectorAll('button')].forEach(item => item.classList.remove('active')); button.classList.add('active'); detail.replaceChildren(node('h3', `第 ${q.number} 題積分排行榜`), scoreTable(q.score_rows || q.rows || [])); }); chooser.append(button); });
    box.append(chooser); detail.append(node('h3', `第 ${selected.number} 題積分排行榜`), scoreTable(selected.score_rows || selected.rows || [])); box.append(detail);
  }
  function renderControls() {
    const controls = document.getElementById('controls'); if (!state.teacher) return; controls.replaceChildren();
    if (state.state === 'PREPARING') { const form = node('form'); form.method = 'post'; form.action = `/activities/${state.id}/control/start/`; form.append(node('input')); form.firstChild.type = 'hidden'; form.firstChild.name = 'csrfmiddlewaretoken'; form.firstChild.value = csrf; const v = node('input'); v.type = 'hidden'; v.name = 'version'; v.value = state.version; form.append(v, node('button', '開始活動', 'primary')); controls.append(form); }
    if (state.state === 'RUNNING') { const form = node('form'); form.method = 'post'; form.action = `/activities/${state.id}/control/finish/`; const token = node('input'); token.type = 'hidden'; token.name = 'csrfmiddlewaretoken'; token.value = csrf; const v = node('input'); v.type = 'hidden'; v.name = 'version'; v.value = state.version; form.append(token, v, node('button', '結束活動並公布全部結果', 'primary')); controls.append(form); }
    if (state.state === 'FINISHED') controls.append(node('p', '活動已結束，所有題目結果均已公布。', 'muted'));
  }
  function showToast(message) {
    let container = document.querySelector('.toast-container');
    if (!container) {
      container = node('div', null, 'toast-container');
      container.setAttribute('aria-live', 'polite');
      container.setAttribute('aria-relevant', 'additions text');
      document.body.append(container);
    }
    const toast = node('div', message, 'toast toast-success');
    toast.setAttribute('role', 'status');
    container.append(toast);
    window.setTimeout(() => {
      toast.remove();
      if (!container.children.length) container.remove();
    }, 3000);
  }
  function renderQuestion(q, drafts) {
    const card = node('article', null, `card question-card question-state-${q.navigation_status}`); card.id = `question-${q.group_id}`;
    const head = node('div', null, 'question-card-head'); head.append(node('h2', label(q)), node('span', statusText(q.navigation_status), `question-status status-${q.navigation_status}`)); card.append(head);
    if (q.description) card.append(node('p', q.description, 'question-description prewrap'));
    if (q.standard_answers) card.append(node('p', `標準答案：${q.standard_answers.join(' ／ ')}`, 'key-answer'));
    const form = node('form', null, 'question-answer-form'); form.dataset.questionId = q.id;
    if (q.children) q.children.forEach(child => { const wrap = node('div', null, 'subquestion'); wrap.append(node('h3', `第 ${child.sub_position} 小題`)); if (child.description) wrap.append(node('p', child.description, 'question-description prewrap')); if (state.teacher) card.append(wrap); else { const input = node('textarea'); input.rows = 3; input.required = true; input.dataset.questionId = child.id; input.value = q.submitted ? (q.answers?.[String(child.id)] || '') : (drafts.get(String(child.id)) ?? ''); input.disabled = state.state !== 'RUNNING' || q.submitted || busy.has(q.group_id); wrap.append(node('label', '本小題答案'), input); form.append(wrap); } });
    else { const input = node('textarea'); input.rows = 3; input.required = true; input.value = q.submitted ? (q.answers?.answer || '') : (drafts.get(String(q.id)) ?? ''); input.disabled = state.state !== 'RUNNING' || q.submitted || busy.has(q.group_id); input.name = 'answer'; form.append(node('label', '本組答案'), input); }
    if (!q.submitted && state.state === 'RUNNING') form.append(node('button', '提交本題答案', 'primary'));
    if (!state.teacher) card.append(form); else if (q.rows) card.append(table(q.rows, q.children));
    if (q.state === 'REVEALED' && q.children) { const key = node('div', null, 'key-answer-list'); key.append(node('strong', '標準答案')); const ol = node('ol'); q.children.forEach(c => ol.append(node('li', `(${c.sub_position}) ${(c.answers || []).join(' ／ ')}`))); key.append(ol); card.append(key); }
    return card;
  }
  function render(next, force = false) {
    if (next.version < version) return;
    if (composing) { pendingRender = {next, force}; return; }
    const previousState = state.state;
    const activityStarted = !state.teacher && previousState === 'PREPARING' && next.state === 'RUNNING';
    const activityFinished = !state.teacher && previousState === 'RUNNING' && next.state === 'FINISHED';
    const drafts = new Map([...document.querySelectorAll('.question-answer-form textarea')].map(input => [input.dataset.questionId, input.value]));
    const focused = document.activeElement?.matches('.question-answer-form textarea') ? {
      questionId: document.activeElement.dataset.questionId,
      start: document.activeElement.selectionStart,
      end: document.activeElement.selectionEnd,
    } : null;
    state = next; version = next.version;
    const phase = document.getElementById('phase'); phase.textContent = state.state_label; phase.className = `badge state-${state.state.toLowerCase()}`; renderControls(); renderScoreboard();
    if (activityStarted) showToast('活動已開始，可以開始作答');
    if (activityFinished) showToast('活動已結束，作答已停止');
    const hasStudentInputs = document.querySelector('#question-list .question-answer-form textarea');
    const keepStudentInputs = !force && !state.teacher && previousState === 'RUNNING' && next.state === 'RUNNING' && hasStudentInputs;
    if (keepStudentInputs) return;
    const nav = document.getElementById('question-nav-items'), list = document.getElementById('question-list'); nav.replaceChildren(); list.replaceChildren();
    if (!state.teacher && state.state === 'PREPARING') {
      list.append(node('div', '尚未開放作答，請等待老師開始活動。', 'notice room-answer-state'));
    } else if (!state.teacher && state.state === 'RUNNING') {
      list.append(node('div', '已開放作答，可以開始作答。', 'notice room-answer-state'));
    } else if (!state.teacher && state.state === 'FINISHED') {
      list.append(node('div', '搶答已結束，作答已停止，請查看活動結果。', 'notice room-answer-state'));
    }
    if (!state.teacher && !state.questions.length && state.state === 'PREPARING') {
      list.append(node('div', '老師尚未匯入題目，請稍候。', 'notice empty'));
    }
    state.questions.forEach(q => { const a = node('a', q.number, `question-nav-item nav-${q.navigation_status}`); a.href = `#question-${q.group_id}`; a.title = statusText(q.navigation_status); nav.append(a); list.append(renderQuestion(q, drafts)); });
    if (focused) {
      const input = [...document.querySelectorAll('.question-answer-form textarea')].find(item => item.dataset.questionId === focused.questionId);
      if (input && !input.disabled) { input.focus({preventScroll: true}); input.setSelectionRange(focused.start, focused.end); }
    }
    document.getElementById('latest-result').hidden = state.state !== 'FINISHED';
  }
  async function refresh(force = false) { const response = await fetch(config.dataset.stateUrl, {headers: {'Accept': 'application/json'}, cache: 'no-store'}); if (!response.ok) throw new Error('請確認登入及連線狀態。'); render(await response.json(), force); const c = document.getElementById('connection'); c.textContent = '● 已連線 · 自動同步'; c.classList.remove('offline'); }
  async function poll() { try { await refresh(); } catch (_) { const c = document.getElementById('connection'); c.textContent = '連線暫時中斷，正在重新同步；已保存答案不會重設。'; c.classList.add('offline'); } setTimeout(poll, 1000); }
  document.getElementById('question-nav-toggle').addEventListener('click', e => { const nav = document.getElementById('question-nav'); const open = nav.classList.toggle('collapsed') === false; e.currentTarget.textContent = open ? '收合' : '展開'; e.currentTarget.setAttribute('aria-expanded', String(open)); });
  const nav = document.getElementById('question-nav'), navHead = nav.querySelector('.question-nav-drag-handle');
  const questionList = document.getElementById('question-list');
  questionList.addEventListener('compositionstart', () => { composing = true; });
  questionList.addEventListener('compositionend', () => {
    composing = false;
    if (pendingRender) { const pending = pendingRender; pendingRender = null; render(pending.next, pending.force); }
  });
  let drag = null;
  const stopDragging = e => {
    if (!drag || (e.pointerId !== undefined && e.pointerId !== drag.pointerId)) return;
    drag = null;
    nav.classList.remove('dragging');
    if (e.pointerId !== undefined && navHead.hasPointerCapture(e.pointerId)) navHead.releasePointerCapture(e.pointerId);
  };
  navHead.addEventListener('pointerdown', e => {
    e.preventDefault();
    const rect = nav.getBoundingClientRect();
    drag = {pointerId: e.pointerId, x: e.clientX, y: e.clientY, left: rect.left, top: rect.top};
    navHead.setPointerCapture(e.pointerId);
    nav.classList.add('dragging');
    nav.style.position = 'fixed'; nav.style.left = `${rect.left}px`; nav.style.top = `${rect.top}px`; nav.style.width = `${rect.width}px`;
  });
  navHead.addEventListener('pointermove', e => { if (!drag || e.pointerId !== drag.pointerId) return; const gutter = 8, maxLeft = Math.max(gutter, window.innerWidth - nav.offsetWidth - gutter), maxTop = Math.max(gutter, window.innerHeight - nav.offsetHeight - gutter); nav.style.left = `${Math.min(maxLeft, Math.max(gutter, drag.left + e.clientX - drag.x))}px`; nav.style.top = `${Math.min(maxTop, Math.max(gutter, drag.top + e.clientY - drag.y))}px`; });
  navHead.addEventListener('pointerup', stopDragging);
  navHead.addEventListener('pointercancel', stopDragging);
  navHead.addEventListener('lostpointercapture', stopDragging);
  questionList.addEventListener('submit', async e => { if (!e.target.matches('.question-answer-form')) return; e.preventDefault(); const form = e.target, qid = form.dataset.questionId, q = state.questions.find(item => String(item.id) === String(qid)); if (!q || busy.has(q.group_id)) return; const requestKey = `quiz-request-${state.id}-${q.group_id}`, requestId = sessionStorage.getItem(requestKey) || crypto.randomUUID(); sessionStorage.setItem(requestKey, requestId); const inputs = [...form.querySelectorAll('textarea')]; const body = inputs.length > 1 ? {answers: Object.fromEntries(inputs.map(i => [i.dataset.questionId, i.value])), request_id: requestId} : {answer: inputs[0].value, request_id: requestId}; busy.add(q.group_id); render(state, true); try { const response = await fetch(`/api/activities/${state.id}/questions/${qid}/submit/`, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf}, body: JSON.stringify(body)}); const data = await response.json(); if (!response.ok) throw new Error(data.error || '提交未完成，請重新確認。'); await refresh(true); } catch (error) { alert(error.message); busy.delete(q.group_id); render(state, true); } });
  render(initial); poll();
})();

(() => {
  'use strict';
  const config = document.getElementById('room-config');
  const csrf = document.querySelector('#csrf-holder input').value;
  const initial = JSON.parse(document.getElementById('initial-state').textContent);
  let state = initial, version = -1, questionId = null, busy = false;
  const node = (tag, text, className) => {
    const el = document.createElement(tag);
    if (text !== undefined && text !== null) el.textContent = String(text);
    if (className) el.className = className;
    return el;
  };
  const table = rows => {
    const wrapper = node('div', null, 'table-wrap'), grid = node('table');
    const head = node('tr');
    ['組別', '回答', '正確性', '速度順位', '提交時間（UTC）'].forEach(label => head.append(node('th', label)));
    grid.append(node('thead')); grid.firstChild.append(head);
    const body = node('tbody');
    rows.forEach(row => {
      const tr = node('tr');
      [row.group, row.submitted ? row.answer : '未作答',
        row.submitted ? (row.correct ? '答對' : '答錯') : '—',
        row.rank === null ? '—' : `第 ${row.rank} 名`, row.time || '—'].forEach((value, index) => {
          tr.append(node('td', value, index === 1 ? 'prewrap' : ''));
        });
      body.append(tr);
    });
    grid.append(body); wrapper.append(grid); return wrapper;
  };
  function button(action, label, question, className = 'primary') {
    const form = node('form'); form.method = 'post';
    form.action = `/activities/${state.id}/control/${action}/`;
    for (const [name, value] of Object.entries({csrfmiddlewaretoken: csrf, version: state.version,
        ...(question ? {question_id: question.id} : {})})) {
      const input = node('input'); input.type = 'hidden'; input.name = name; input.value = value; form.append(input);
    }
    const control = node('button', label, className); form.append(control);
    return form;
  }
  function render(next) {
    if (next.version < version) return;
    const changed = next.version !== version;
    state = next; version = next.version;
    document.getElementById('phase').textContent = state.state_label;
    document.getElementById('results-title').textContent = state.state === 'FINISHED' ? '整場活動 · 全部題目回顧' : '已公布的題目';
    if (state.teacher && changed) {
      const controls = document.getElementById('controls'); controls.replaceChildren();
      if (state.state === 'PREPARING') controls.append(button('start', '準備完成，開始活動'));
      if (state.state === 'RUNNING') {
        if (state.current) controls.append(button('close', `結束第 ${state.current.number} 題並公布`, state.current));
        else if (state.next_question) controls.append(button('open', `開放第 ${state.next_question.number} 題`, state.next_question));
        controls.append(button('finish', '結束整場活動', null, 'secondary'));
      }
      if (state.state === 'FINISHED') controls.append(node('p', '活動已結束，可回顧全部結果並匯出學習單。', 'muted'));
    }
    const current = state.current;
    document.getElementById('current-label').textContent = current ? '現在作答' : '課堂狀態';
    document.getElementById('current-title').textContent = current ? `第 ${current.number} 題` :
      state.state === 'FINISHED' ? '本場活動已結束' : state.state === 'PREPARING' ? '等待教師開始活動' : '等待教師開放下一題';
    document.getElementById('current-note').textContent = current ?
      (state.teacher ? '各組作答狀況僅教師可見。' : '以本組答案提交；題目結束後一起看結果。') : '已公布題目的結果保留在下方。';
    const live = document.getElementById('live-rows');
    live.replaceChildren();
    if (state.teacher && current) live.append(table(current.rows));
    if (!state.teacher) {
      const form = document.getElementById('answer-form'), answer = document.getElementById('answer');
      if ((current?.id || null) !== questionId) {
        questionId = current?.id || null; answer.value = '';
        document.getElementById('answer-status').textContent = '';
      }
      if (current?.submitted) answer.value = current.answer;
      answer.disabled = !current || current.submitted || busy;
      document.getElementById('submit-button').disabled = answer.disabled;
      form.hidden = !current;
      if (current?.submitted) document.getElementById('answer-status').textContent = '✓ 本組答案已保存，等待教師公布結果。';
    }
    const results = document.getElementById('results'); results.replaceChildren();
    if (!state.results.length) results.append(node('div', '題目結束後，結果會出現在這裡。', 'empty card'));
    state.results.forEach(question => {
      const card = node('article', null, 'card');
      card.append(node('h3', `第 ${question.number} 題`));
      if (question.state === 'NOT_RUN') card.append(node('p', '未進行', 'muted'));
      else {
        card.append(node('p', `標準答案：${question.answers.join(' ／ ')}`, 'key-answer'));
        card.append(table(question.rows));
      }
      results.append(card);
    });
  }
  async function refresh() {
    const response = await fetch(config.dataset.stateUrl, {headers: {'Accept': 'application/json'}, cache: 'no-store'});
    if (!response.ok || response.redirected) throw new Error('請確認登入及連線狀態。');
    render(await response.json());
    const connection = document.getElementById('connection');
    connection.textContent = '● 已連線 · 自動同步'; connection.classList.remove('offline');
  }
  async function poll() {
    try { await refresh(); }
    catch (_) {
      const connection = document.getElementById('connection');
      connection.textContent = '連線暫時中斷，正在重新同步；已保存答案不會重設。'; connection.classList.add('offline');
    }
    setTimeout(poll, 1000);
  }
  document.getElementById('answer-form')?.addEventListener('submit', async event => {
    event.preventDefault();
    if (busy || !state.current || state.current.submitted) return;
    const question = state.current.id, answer = document.getElementById('answer').value;
    const storageKey = `quiz-request-${state.id}-${question}`;
    let id = sessionStorage.getItem(storageKey);
    if (!id) { id = crypto.randomUUID(); sessionStorage.setItem(storageKey, id); }
    busy = true; render(state);
    const message = document.getElementById('answer-status'); message.textContent = '正在保存本組答案…';
    try {
      const response = await fetch(`/api/activities/${state.id}/questions/${question}/submit/`, {
        method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf},
        body: JSON.stringify({answer, request_id: id}),
      });
      if (response.redirected) throw new Error('登入狀態已變更，請重新登入。');
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || '提交未完成，請重新載入確認。');
      await refresh();
    } catch (error) { message.textContent = error.message || '未收到確認，請先核對狀態；重試使用相同提交識別。'; }
    finally { busy = false; render(state); }
  });
  render(initial); poll();
})();

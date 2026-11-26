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
  const questionTag = question => node(
    'span', question.kind_label || '單題',
    `question-tag ${question.kind === 'group' || question.kind_label === '題組' ? 'tag-group' : 'tag-single'}`
  );
  const questionHeading = question => {
    const heading = node('h3');
    heading.append(questionTag(question), node('span', `第 ${question.number} 題`));
    return heading;
  };
  const resultCard = question => {
    const card = node('article', null, 'card');
    card.append(questionHeading(question));
    if (question.state === 'NOT_RUN') card.append(node('p', '未進行', 'muted'));
    else if (question.children) {
      const answerBlock = node('div', null, 'key-answer-list');
      answerBlock.append(node('strong', '標準答案'));
      const answerList = node('ol');
      question.children.forEach(child => {
        answerList.append(node('li', `(${child.sub_position ?? child.number}) ${child.answers.join(' ／ ')}`));
      });
      answerBlock.append(answerList);
      card.append(answerBlock);
      card.append(groupTable(question.rows, question.children, true));
    } else {
      card.append(node('p', `標準答案：${question.answers.join(' ／ ')}`, 'key-answer'));
      card.append(table(question.rows));
    }
    return card;
  };
  const table = rows => {
    const wrapper = node('div', null, 'table-wrap'), grid = node('table');
    const head = node('tr');
    ['組別', '回答', '正確性', '速度順位', '提交時間（UTC）'].forEach(label => head.append(node('th', label)));
    grid.append(node('thead')); grid.firstChild.append(head);
    const body = node('tbody');
    rows.forEach(row => {
      const tr = node('tr');
      const correctness = row.submitted ? (row.correct ? '答對' : '答錯') : '—';
      [row.group, row.submitted ? row.answer : '未作答', correctness,
        row.rank === null ? '—' : `第 ${row.rank} 名`, row.time || '—'].forEach((value, index) => {
          const className = index === 1 ? 'prewrap' :
            index === 2 && row.submitted && !row.correct ? 'answer-wrong' : '';
          tr.append(node('td', value, className));
        });
      body.append(tr);
    });
    grid.append(body); wrapper.append(grid); return wrapper;
  };
  const groupTable = (rows, children, showCorrectness) => {
    children = [...children].sort((a, b) => (a.sub_position ?? a.number) - (b.sub_position ?? b.number));
    const wrapper = node('div', null, 'table-wrap'), grid = node('table');
    const head = node('tr');
    ['組別', ...children.map(child => `回答 (${child.sub_position ?? child.number})`), '正確性', '速度順位', '提交時間（UTC）']
      .forEach(label => head.append(node('th', label)));
    grid.append(node('thead')); grid.firstChild.append(head);
    const body = node('tbody');
    rows.forEach(row => {
      const tr = node('tr'); tr.append(node('td', row.group));
      children.forEach(child => {
        const answer = row.answers?.[String(child.id)];
        const cell = node('td', null, 'prewrap');
        if (!row.submitted) {
          cell.textContent = '未作答';
        } else {
          cell.append(node('span', answer?.answer ?? ''));
          if (showCorrectness && answer) {
            cell.append(node('small', answer.correct ? '答對' : '答錯',
              answer.correct ? 'answer-correctness' : 'answer-correctness answer-wrong'));
          }
        }
        tr.append(cell);
      });
      const answers = row.answers || {};
      const correctCount = Number.isFinite(row.correct_count)
        ? row.correct_count
        : children.reduce((count, child) => count + (answers[String(child.id)]?.correct ? 1 : 0), 0);
      const totalCount = Number.isFinite(row.total_count) ? row.total_count : children.length;
      const correctness = row.submitted && showCorrectness ? `${correctCount}/${totalCount}` : '—';
      tr.append(node('td', correctness));
      tr.append(node('td', row.rank === null ? '—' : `第 ${row.rank} 名`));
      tr.append(node('td', row.time || '—'));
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
    const phase = document.getElementById('phase');
    phase.textContent = state.state_label;
    phase.classList.remove('state-preparing', 'state-running', 'state-finished');
    phase.classList.add(`state-${state.state.toLowerCase()}`);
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
    const currentTitle = document.getElementById('current-title');
    if (current) {
      currentTitle.replaceChildren(questionTag(current), node('span', `第 ${current.number} 題`));
    } else {
      currentTitle.textContent = state.state === 'FINISHED' ? '本場活動已結束' :
        state.state === 'PREPARING' ? '等待教師開始活動' : '等待教師開放下一題';
    }
    document.getElementById('current-note').textContent = current ?
      (state.teacher ? '各組作答狀況僅教師可見。' : '以本組答案提交；題目結束後一起看結果。') : '已公布題目的結果保留在下方。';
    const live = document.getElementById('live-rows');
    live.replaceChildren();
    if (state.teacher && current) {
      live.append(current.children?.length > 1 ? groupTable(current.rows, current.children, true) : table(current.rows));
    }
    if (!state.teacher) {
      const form = document.getElementById('answer-form'), answer = document.getElementById('answer');
      const previousQuestionId = questionId;
      const draftAnswers = Object.fromEntries([...document.querySelectorAll('#group-answers textarea')]
        .map(input => [input.dataset.questionId, input.value]));
      const sameQuestion = (current?.id || null) === previousQuestionId;
      if (!sameQuestion) {
        questionId = current?.id || null; answer.value = '';
        document.getElementById('answer-status').textContent = '';
      }
      const groupAnswers = document.getElementById('group-answers');
      const singleLabel = document.getElementById('single-answer-label');
      const activeInput = document.activeElement?.matches('#group-answers textarea') ? document.activeElement : null;
      const activeQuestionId = activeInput?.dataset.questionId;
      const activeSelection = activeInput ? [activeInput.selectionStart, activeInput.selectionEnd] : null;
      groupAnswers.replaceChildren();
      if (current?.children?.length > 1) {
        singleLabel.hidden = true; answer.hidden = true; answer.required = false;
        current.children.forEach(child => {
          const label = node('label', `子題 ${child.number}`);
          const input = node('textarea'); input.dataset.questionId = child.id; input.rows = 3;
          input.maxLength = 10000; input.required = true; input.disabled = !current || current.submitted || busy;
          const serverAnswer = current.answers?.[String(child.id)];
          input.value = current.submitted ? (serverAnswer || '') :
            (sameQuestion ? (draftAnswers[String(child.id)] || '') : '');
          groupAnswers.append(label, input);
          if (activeQuestionId === String(child.id) && !input.disabled) {
            input.focus();
            if (activeSelection) input.setSelectionRange(...activeSelection);
          }
        });
      } else {
        singleLabel.hidden = false; answer.hidden = false; answer.required = true;
      }
      if (current?.submitted) answer.value = current.answer;
      answer.disabled = !current || current.submitted || busy;
      document.getElementById('submit-button').disabled = answer.disabled;
      form.hidden = !current;
      if (current?.submitted) document.getElementById('answer-status').textContent = '✓ 本組答案已保存，等待教師公布結果。';
    }
    const latest = document.getElementById('latest-result'); latest.replaceChildren();
    if (state.results.length) {
      latest.hidden = false;
      latest.append(node('h2', '最近公布結果'));
      latest.append(resultCard(state.results[state.results.length - 1]));
    } else latest.hidden = true;
    const results = document.getElementById('results'); results.replaceChildren();
    if (!state.results.length) results.append(node('div', '題目結束後，結果會出現在這裡。', 'empty card'));
    state.results.forEach(question => results.append(resultCard(question)));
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
    const question = state.current.id;
    const storageKey = `quiz-request-${state.id}-${question}`;
    let id = sessionStorage.getItem(storageKey);
    if (!id) { id = crypto.randomUUID(); sessionStorage.setItem(storageKey, id); }
    busy = true; render(state);
    const message = document.getElementById('answer-status'); message.textContent = '正在保存本組答案…';
    const groupInputs = [...document.querySelectorAll('#group-answers textarea')];
    const answers = Object.fromEntries(groupInputs.map(input => [input.dataset.questionId, input.value]));
    const body = groupInputs.length ? {answers, request_id: id} :
      {answer: document.getElementById('answer').value, request_id: id};
    try {
      const response = await fetch(`/api/activities/${state.id}/questions/${question}/submit/`, {
        method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf},
        body: JSON.stringify(body),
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

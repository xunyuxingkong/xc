(() => {
  'use strict';
  const $ = selector => document.querySelector(selector);
  const escape = value => String(value).replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  const allQuestions = window.KNOWLEDGE_DATA?.questions || [];
  const questions = allQuestions.filter(q => ['published','draft','verified'].includes(q.status));
  const ANSWER_VERSION = 2;
  const POLL_INTERVAL = 3000;
  const state = {question:null, answer:null, submitted:false, elapsed:0, started:0, dirty:false, saveTimer:0, draft:null, pollTimer:0, server:null};
  const storageKey = id => `xingce-practice-answer-v${ANSWER_VERSION}:${id}`;

  $('#export-legacy').onclick = () => {
    const records = {};
    try {
      for (const question of questions) {
        const value = localStorage.getItem(storageKey(question.id));
        if (value) records[question.id] = JSON.parse(value);
      }
    } catch (_) {
      setStatus('读取旧作答记录失败', 'error');
      return;
    }
    const blob = new Blob([JSON.stringify({format:'xingce-browser-answers-v2', records}, null, 2)], {type:'application/json'});
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'xingce-browser-answers.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  function currentElapsed() { return state.elapsed + (state.started ? Date.now() - state.started : 0); }
  function clock(ms) { return new Date(ms).toLocaleTimeString('zh-CN',{hour12:false}); }
  function setStatus(text, kind) {
    const node = $('#save-state');
    node.textContent = text;
    node.classList.toggle('save-error', kind === 'error');
    node.classList.toggle('save-warn', kind === 'warn');
  }
  function setDraftMessage(text, kind) {
    const node = $('#draft-meta');
    node.textContent = text;
    node.classList.toggle('save-error', kind === 'error');
    node.classList.toggle('save-warn', kind === 'warn');
  }
  function showEmpty(text) {
    $('#preview-image').hidden = true;
    $('#preview-image').removeAttribute('src');
    const empty = $('#preview-empty');
    empty.hidden = false; empty.textContent = text;
  }
  function showPreview(draft) {
    const image = $('#preview-image');
    image.src = `${draft.preview_url}?v=${draft.preview_updated_at}`;
    image.hidden = false;
    $('#preview-empty').hidden = true;
    setDraftMessage(`草稿保存于 ${clock(draft.updated_at)} · 预览更新于 ${clock(draft.preview_updated_at)}`, 'ok');
  }

  /* 答案与用时仍保存在浏览器本地，和 .xopp 草稿相互独立。 */
  function persist() {
    if (!state.question) return true;
    clearTimeout(state.saveTimer); state.saveTimer = 0;
    try {
      localStorage.setItem(storageKey(state.question.id), JSON.stringify({version:ANSWER_VERSION, answer:state.answer, submitted:state.submitted, elapsed:currentElapsed()}));
    } catch (error) {
      state.dirty = true;
      const quota = error?.name === 'QuotaExceededError' || error?.name === 'NS_ERROR_DOM_QUOTA_REACHED' || error?.code === 22;
      setStatus(quota ? '答案保存失败：浏览器存储已满，请清理站点数据' : '答案保存失败，内容仍在本页，请点击重试', 'error');
      $('#retry').hidden = false;
      return false;
    }
    state.dirty = false;
    setStatus('答案已保存', 'ok');
    $('#retry').hidden = true;
    return true;
  }
  function persistSoon() {
    if (!state.question) return;
    clearTimeout(state.saveTimer);
    state.saveTimer = setTimeout(persist, 250);
  }
  function flushPersist() {
    if (state.saveTimer) { clearTimeout(state.saveTimer); state.saveTimer = 0; }
    return persist();
  }
  function loadQuestion(question) {
    clearTimeout(state.saveTimer); state.saveTimer = 0;
    let saved = null; let readError = false;
    try { saved = JSON.parse(localStorage.getItem(storageKey(question.id)) || 'null'); }
    catch (_) { readError = true; }
    if (saved !== null && typeof saved !== 'object') saved = null;
    state.question = question;
    state.answer = typeof saved?.answer === 'string' ? saved.answer : null;
    state.submitted = Boolean(saved?.submitted);
    state.elapsed = Number.isFinite(saved?.elapsed) ? Math.max(0,saved.elapsed) : 0;
    state.started = state.submitted ? 0 : Date.now(); state.dirty = false;
    $('#retry').hidden = true;
    $('#question-select').value = question.id;
    renderQuestion(); updateTimer();
    if (readError) setStatus('答案读取失败，已按未作答开始', 'error');
    else if (saved) setStatus('已恢复答案', 'ok');
    else setStatus('准备就绪', 'idle');
    loadDraft();
  }
  function renderQuestion() {
    const q = state.question;
    $('#question').innerHTML = `<div class="question-meta">${escape(q.id)} · ${q.status === 'published' ? '已发布' : '草稿 · 未审核'} · ${q.source.type === 'original' ? '原创练习' : q.source.verified ? '来源已核实' : '来源未核实'}</div><h2>题目</h2><p class="question-stem">${escape(q.stem)}</p>`;
    if (q.question_type === 'calculation') {
      $('#answer').innerHTML = `<label>你的答案 <input id="calculation" type="text" autocomplete="off" ${state.submitted?'disabled':''}></label>`;
      const input = $('#calculation');
      input.value = state.answer ?? '';
      input.oninput = () => { state.answer = input.value; $('#submit').disabled = state.submitted || !input.value.trim(); persistSoon(); };
      input.onblur = () => flushPersist();
    } else {
      $('#answer').innerHTML = q.options.map(option => `<button class="option ${state.answer === option.key ? 'active':''}" data-answer="${escape(option.key)}" ${state.submitted?'disabled':''}>${escape(option.key)}　${escape(option.text)}</button>`).join('');
      $('#answer').querySelectorAll('[data-answer]').forEach(button => button.onclick = () => {state.answer = button.dataset.answer; persist(); renderQuestion();});
    }
    $('#submit').disabled = state.submitted || !String(state.answer ?? '').trim();
    const answers = q.correct_answer.map(k => q.options.find(option => option.key === k)?.text || k);
    const correct = q.question_type === 'calculation' ? answers.some(a => a.trim() === String(state.answer ?? '').trim()) : q.correct_answer.includes(state.answer);
    $('#solution').innerHTML = state.submitted ? `<div class="feedback"><strong>${correct?'回答正确':'回答错误'} · 正确答案 ${escape(q.question_type === 'calculation' ? answers.join('、') : q.correct_answer.join('、'))}</strong>${q.solutions.map(solution => `<p>${solution.type === 'shortcut' ? '速解':'常规解法'}：${escape(solution.content)}</p>`).join('')}</div>` : '';
  }
  function updateTimer() {
    if (!state.question) return;
    const seconds = Math.floor(currentElapsed()/1000);
    $('#timer').textContent = `${String(Math.floor(seconds/60)).padStart(2,'0')}:${String(seconds%60).padStart(2,'0')}`;
  }

  /* 草稿：文件由本地服务管理，页面只读取状态、触发导出和打开 Xournal++。 */
  async function api(path, options) {
    const headers = options?.method === 'POST'
      ? {'X-Xingce-Session': state.server?.session_token || ''}
      : {};
    const response = await fetch(path, {cache:'no-store', ...options, headers});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `请求失败（${response.status}）`);
    return data;
  }
  function setDraftControls(enabled) {
    ['#open-draft','#refresh-draft','#reset-draft'].forEach(selector => {$(selector).disabled = !enabled;});
  }
  async function checkServer() {
    if (location.protocol === 'file:') {
      state.server = {available:false};
      setDraftControls(false);
      setDraftMessage('草稿服务未连接：请运行 python scripts/practice_server.py，并用它打印的地址打开本页。', 'error');
      showEmpty('草稿纸需要本地服务与 Xournal++。');
      return false;
    }
    try {
      state.server = await api('/api/status');
      setDraftControls(Boolean(state.server.available));
      if (!state.server.available) setDraftMessage('未找到 Xournal++，草稿预览与打开不可用。', 'warn');
      return true;
    } catch (_) {
      state.server = {available:false};
      setDraftControls(false);
      setDraftMessage('草稿服务未连接：请运行 python scripts/practice_server.py 后刷新本页。', 'error');
      showEmpty('草稿服务未启动。');
      return false;
    }
  }
  function stopPolling() {
    if (state.pollTimer) clearInterval(state.pollTimer);
    state.pollTimer = 0;
  }
  function startPolling() {
    stopPolling();
    state.pollTimer = setInterval(async () => {
      const id = state.question?.id;
      if (!id) return;
      try {
        const draft = await api(`/api/drafts/${id}`);
        if (state.question?.id !== id) return;
        const previous = state.draft?.updated_at ?? null;
        state.draft = draft;
        if (draft.exists && draft.updated_at !== previous) await renderDraft();
      } catch (_) { /* 服务暂时不可用，下一轮再试 */ }
    }, POLL_INTERVAL);
  }
  async function loadDraft() {
    const id = state.question?.id;
    if (!id) return;
    stopPolling(); state.draft = null;
    if (location.protocol === 'file:') { await checkServer(); return; }
    setDraftMessage('正在读取草稿…');
    showEmpty('正在读取草稿…');
    $('#download-draft').hidden = true;
    try {
      const draft = await api(`/api/drafts/${id}`);
      if (state.question?.id !== id) return;
      state.draft = draft;
      const download = $('#download-draft');
      download.href = `/drafts/${id}.xopp`;
      download.hidden = !draft.exists;
      if (!draft.exists) { showEmpty('还没有草稿，点击「用 Xournal++ 编辑」开始书写。'); setDraftMessage('尚未创建草稿文件'); return; }
      if (draft.stale || !draft.preview_updated_at) { await renderDraft(); return; }
      showPreview(draft);
    } catch (error) {
      showEmpty('草稿读取失败。');
      setDraftMessage(`草稿读取失败：${error.message}`, 'error');
    }
  }
  async function renderDraft() {
    const id = state.question?.id;
    if (!id) return;
    setDraftMessage('正在生成预览…');
    try {
      const draft = await api(`/api/drafts/${id}/render`, {method:'POST'});
      if (state.question?.id !== id) return;
      state.draft = draft;
      $('#download-draft').hidden = false;
      showPreview(draft);
    } catch (error) {
      setDraftMessage(`预览生成失败：${error.message}`, 'error');
    }
  }
  async function openDraft() {
    const id = state.question?.id;
    if (!id) return;
    if (Date.now() - (state.openAt || 0) < 2000) return;  // 避免连点打开多个窗口
    state.openAt = Date.now();
    setDraftMessage('正在启动 Xournal++…');
    try {
      const draft = await api(`/api/drafts/${id}/open`, {method:'POST'});
      state.draft = draft;
      $('#download-draft').hidden = false;
      setDraftMessage('已在 Xournal++ 中打开；在 Xournal++ 中保存后，本页会自动更新预览。', 'ok');
      startPolling();
    } catch (error) {
      setDraftMessage(`无法打开 Xournal++：${error.message}`, 'error');
    }
  }
  async function resetDraft() {
    const id = state.question?.id;
    if (!id) return;
    if (!confirm('清空本题草稿？原 .xopp 会备份到 drafts/.backup/ 后重新创建。')) return;
    stopPolling();
    setDraftMessage('正在重置草稿…');
    try {
      const draft = await api(`/api/drafts/${id}/reset`, {method:'POST'});
      state.draft = draft;
      $('#download-draft').hidden = true;
      showEmpty('草稿已清空，点击「用 Xournal++ 编辑」重新书写。');
      setDraftMessage('草稿已清空，原文件已备份到 drafts/.backup/', 'ok');
    } catch (error) {
      setDraftMessage(`清空失败：${error.message}`, 'error');
    }
  }

  $('#open-draft').onclick = openDraft;
  $('#refresh-draft').onclick = loadDraft;
  $('#reset-draft').onclick = resetDraft;
  $('#retry').onclick = () => {flushPersist();};
  $('#submit').onclick = () => {
    if (!String(state.answer ?? '').trim() || state.submitted) return;
    state.elapsed = currentElapsed(); state.started = 0; state.submitted = true;
    renderQuestion(); flushPersist(); updateTimer();
  };
  $('#reset-answer').onclick = () => {
    if (state.submitted && !confirm('重新作答会清除本题答案和用时，草稿不受影响。继续？')) return;
    state.answer = null; state.submitted = false; state.elapsed = 0; state.started = Date.now();
    renderQuestion(); flushPersist(); updateTimer();
  };
  $('#question-select').onchange = event => {
    if (!persist()) {setStatus('当前题目答案尚未保存成功，已阻止切题；请先点击重试保存', 'error'); event.target.value = state.question.id; return;}
    const previous = state.question.id;
    try { loadQuestion(questions.find(q => q.id === event.target.value) || null); }
    catch (_) { event.target.value = previous; }
  };
  $('#start').onclick = async () => {
    if (!questions.length) {$('#intro').innerHTML = '<h2>暂无可练习的题目</h2>'; return;}
    $('#question-select').innerHTML = questions.map((q,i) => `<option value="${escape(q.id)}">${i+1}. ${escape(q.id)}${q.status === 'published' ? '' : ' · 草稿'}</option>`).join('');
    $('#intro').hidden = true; $('#workbench').hidden = false;
    await checkServer();
    loadQuestion(questions[0]);
  };
  const divider = $('#divider');
  function resize(clientX) {const rect = splitRect(); const percent = Math.max(30,Math.min(70,(clientX-rect.left)/rect.width*100)); $('#split').style.setProperty('--left',`calc(${percent}% - 5px)`); divider.setAttribute('aria-valuenow',String(Math.round(percent)));}
  function splitRect() { return $('#split').getBoundingClientRect(); }
  divider.onpointerdown = event => {divider.setPointerCapture(event.pointerId); resize(event.clientX);};
  divider.onpointermove = event => {if (divider.hasPointerCapture(event.pointerId)) resize(event.clientX);};
  divider.onkeydown = event => {if (!['ArrowLeft','ArrowRight'].includes(event.key)) return; event.preventDefault(); const rect = splitRect(); resize(rect.left+rect.width*(Number(divider.getAttribute('aria-valuenow'))+(event.key === 'ArrowRight'?2:-2))/100);};
  setInterval(updateTimer,1000);
  window.addEventListener('pagehide', () => {stopPolling(); flushPersist();});
  window.addEventListener('beforeunload', event => {stopPolling(); if (!flushPersist()) {event.preventDefault(); event.returnValue = '';}});
  document.addEventListener('visibilitychange', () => {if (document.visibilityState === 'hidden') flushPersist();});
  checkServer();
})();

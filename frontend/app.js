(() => {
  'use strict';
  const $ = selector => document.querySelector(selector);
  const escape = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const storage = {get(key) { try { return localStorage.getItem(key); } catch (_) { return null; } }, set(key,value) { try { localStorage.setItem(key,value); } catch (_) {} }};
  const data = window.KNOWLEDGE_DATA;
  if (!data || !data.taxonomy || !Array.isArray(data.nodes)) {
    $('#content').innerHTML = '<div class="empty-state"><div class="empty-symbol">!</div><h2>知识数据加载失败</h2><p>请在项目根目录执行 python scripts/build_frontend_data.py 后重新打开页面。</p></div>';
    return;
  }
  const nodes = new Map(data.nodes.map(node => [node.meta.id,node]));
  const questions = new Map((data.questions || []).map(question => [question.id, question]));
  const state = {drafts:false, query:'', selected:null, n:3};
  const openBranches = new Set();
  let treeWasFiltered = false;
  const statusText = {draft:'草稿 · 未审核', verified:'已校验 · 未发布', published:'已发布', deprecated:'已弃用', candidate:'候选'};
  const eligible = node => node && (node.meta.status === 'published' || (state.drafts && ['draft','verified'].includes(node.meta.status)));
  const searchText = node => {
    const category = data.taxonomy.categories.find(cat => cat.id === node.meta.category_id);
    const model = category?.models.find(item => item.id === node.meta.model_id);
    return [JSON.stringify(node.meta), category?.name, model?.name, node.body, ...node.meta.question_ids.map(id => questions.get(id)?.stem || '')].join(' ').toLowerCase();
  };
  const matches = node => !state.query || searchText(node).includes(state.query);
  function math(latex) {
    // 只解析知识库当前使用的基本 LaTeX；无法解析时安全显示源码。
    let pos = 0;
    function group() {
      if (latex[pos] !== '{') throw Error('expected group');
      pos++; const content = sequence('}');
      if (latex[pos++] !== '}') throw Error('unclosed group');
      return `<mrow>${content}</mrow>`;
    }
    function atom() {
      let char = latex[pos++];
      if (char === '{') { pos--; return group(); }
      if (char === '\\') {
        const command = (latex.slice(pos).match(/^[a-zA-Z]+/) || [])[0];
        if (!command) throw Error('unknown command');
        pos += command.length;
        if (command === 'frac') return `<mfrac>${group()}${group()}</mfrac>`;
        if (command === 'bar') { while (latex[pos] === ' ') pos++; return `<mover>${atom()}<mo>¯</mo></mover>`; }
        if (command === 'cdots') return '<mo>⋯</mo>';
        throw Error('unsupported command');
      }
      if (/\d/.test(char)) return `<mn>${char}</mn>`;
      if (/[a-zA-Z]/.test(char)) return `<mi>${char}</mi>`;
      return `<mo>${escape(char)}</mo>`;
    }
    function sequence(stop) {
      let out = '';
      while (pos < latex.length && latex[pos] !== stop) {
        if (latex[pos] === ' ') { pos++; continue; }
        let base = atom();
        while (latex[pos] === '^' || latex[pos] === '_') {
          const op = latex[pos++], exponent = atom();
          base = op === '^' ? `<msup>${base}${exponent}</msup>` : `<msub>${base}${exponent}</msub>`;
        }
        out += base;
      }
      return out;
    }
    try { const out = sequence(null); return `<math xmlns="http://www.w3.org/1998/Math/MathML" aria-label="${escape(latex)}">${out}</math>`; }
    catch (_) { return `<code>${escape(latex)}</code>`; }
  }
  function tree(openNode) {
    const container = $('#tree');
    const clearedSearch = treeWasFiltered && !state.query;
    if (!treeWasFiltered) {
      for (const branch of container.querySelectorAll('[data-branch]')) {
        if (branch.open) openBranches.add(branch.dataset.branch);
        else openBranches.delete(branch.dataset.branch);
      }
    }
    if (openNode) {
      openBranches.add(openNode.meta.category_id);
      openBranches.add(openNode.meta.model_id);
    }
    treeWasFiltered = Boolean(state.query);
    const branchAttributes = id => `data-branch="${escape(id)}"${treeWasFiltered || openBranches.has(id) ? ' open' : ''}`;
    let count = 0;
    const html = data.taxonomy.categories.map(cat => {
      const models = cat.models.map(model => {
        const leaves = model.nodes.map(item => {
          const node = nodes.get(item.id);
          if (eligible(node) && matches(node)) {
            count++;
            const label = node.meta.status === 'published' ? '' : ` · ${node.meta.status === 'verified' ? '已校验' : '草稿'}`;
            return `<button class="leaf ${state.selected === item.id ? 'active' : ''}" data-node="${escape(item.id)}" ${state.selected === item.id ? 'aria-current="page"' : ''}>${escape(item.name)}${label}</button>`;
          }
          if (state.drafts && item.status === 'candidate' && (!state.query || `${item.name} ${item.id} ${model.name} ${cat.name}`.toLowerCase().includes(state.query))) return `<span class="leaf candidate">${escape(item.name)} · 候选</span>`;
          return '';
        }).join('');
        if (!leaves) return '';
        return `<details ${branchAttributes(model.id)}><summary>${escape(model.name)}</summary>${leaves}</details>`;
      }).join('');
      if (!models) return '';
      return `<details ${branchAttributes(cat.id)}><summary>${escape(cat.name)}</summary>${models}</details>`;
    }).join('');
    container.innerHTML = html || '<p class="tree-empty">没有匹配的知识节点。</p>';
    setText('#tree-count', `${count} 个节点`);
    for (const button of container.querySelectorAll('[data-node]')) {
      button.addEventListener('click', () => select(button.dataset.node));
      if ((openNode || clearedSearch) && button.dataset.node === state.selected && button.getClientRects().length) {
        const viewport = container.getBoundingClientRect();
        const item = button.getBoundingClientRect();
        if (item.top < viewport.top) container.scrollTop += item.top - viewport.top;
        if (item.bottom > viewport.bottom) container.scrollTop += item.bottom - viewport.bottom;
      }
    }
  }
  function setText(selector, value) {
    const element = $(selector);
    if (element.textContent !== value) element.textContent = value;
  }
  function requestedNode() {
    try { return nodes.get(decodeURIComponent(location.hash.slice(1))); }
    catch (_) { return undefined; }
  }
  function resolveNode() {
    const requested = requestedNode();
    if (requested) return eligible(requested) ? requested : null;
    const last = nodes.get(storage.get('xingce-last-node'));
    if (eligible(last) && matches(last)) return last;
    return [...nodes.values()].find(node => eligible(node) && matches(node)) ?? null;
  }
  function showNode(node) {
    state.selected = node?.meta.id ?? null;
    tree(node);
    render();
  }
  function focusReader() {
    $('.node-title')?.focus();
  }
  function select(id) {
    const node = nodes.get(id);
    if (!eligible(node)) return;
    storage.set('xingce-last-node', id);
    if (requestedNode() !== node) {
      // 记录无片段时正在阅读的节点，使后退也能恢复第一次选中的内容。
      if (!location.hash && state.selected && state.selected !== id) {
        history.replaceState(null, '', `#${encodeURIComponent(state.selected)}`);
      }
      history.pushState(null, '', `#${encodeURIComponent(id)}`);
    }
    showNode(node);
    focusReader();
  }
  function article(body) {
    const sections = body.split(/^##\s+/m).slice(1);
    return sections.map((section,i) => {
      const lines = section.trim().split('\n'); const title = lines.shift();
      const text = lines.join('\n').trim();
      const paragraphs = text.split(/\n\s*\n/).filter(Boolean).map(p => {
        const parts = p.split(/(\$\$[\s\S]*?\$\$)/g);
        return `<p>${parts.map(part => part.startsWith('$$') && part.endsWith('$$') ? math(part.slice(2,-2).trim()) : escape(part).replace(/\n/g,'<br>')).join('')}</p>`;
      }).join('');
      return `<section id="section-${i}"><h2>${escape(title)}</h2>${paragraphs}</section>`;
    }).join('');
  }
  function diagram() {
    return `<div class="diagram">
      <h3>和值频数示意</h3>
      <label for="n">数值个数 n <strong id="n-value"></strong></label>
      <input id="n" type="range" min="1" max="10" value="${state.n}">
      <div class="bars" aria-hidden="true"></div>
      <p class="diagram-result" id="frequencies"></p>
      <p class="diagram-result">同和值方案数：<output id="same-sum" for="n"></output></p>
    </div>`;
  }
  function updateDiagram() {
    const frequencies = Array.from({length:2*state.n-1}, (_,i) => state.n - Math.abs(i-state.n+1));
    const sum = frequencies.reduce((a,v) => a+v*v,0);
    setText('#n-value', `= ${state.n}`);
    $('.bars').innerHTML = frequencies.map(value => `<div class="bar">${value}<i style="height:${value/state.n*85}px"></i></div>`).join('');
    setText('#frequencies', `频数：${frequencies.join('、')}`);
    $('#same-sum').value = String(sum);
  }
  function render() {
    const node = nodes.get(state.selected);
    if (!eligible(node)) {
      const hasPublished = [...nodes.values()].some(item => item.meta.status === 'published');
      const title = state.drafts ? '选择一个知识节点' : hasPublished ? '请选择已发布的知识节点' : '暂无已发布的知识节点';
      $('#content').innerHTML = `<div class="empty-state"><div class="empty-symbol">▤</div><h2>${title}</h2><p>${state.drafts ? '从目录选择节点，或清除搜索查看全部内容。候选分类尚无知识内容。' : '打开草稿预览可查看待审核的知识内容。'}</p>${state.drafts ? '' : '<button class="button primary" id="preview">查看草稿</button>'}</div>`;
      $('#context').innerHTML = '<h2>阅读提示</h2><p>已发布内容会显示在知识目录中。草稿仅供预览，不能视为审核完成。</p>';
      const preview = $('#preview');
      if (preview) preview.onclick = () => {
        $('#show-drafts').checked = true;
        toggleDrafts();
        if (state.selected) focusReader();
        else $('#search').focus();
      };
      return;
    }
    const meta = node.meta, cat = data.taxonomy.categories.find(c => c.id === meta.category_id), model = cat?.models.find(m => m.id === meta.model_id);
    const moduleName = data.taxonomy.modules?.find(item => item.id === meta.module)?.name || '数量关系';
    const f = meta.formulas[0], q = questions.get(meta.question_ids[0]);
    $('#content').innerHTML = `<div class="crumb">${escape(moduleName)} <span> / </span> ${escape(cat?.name || '')} <span> / </span> ${escape(model?.name || '')}</div><h2 class="node-title" tabindex="-1">${escape(meta.title)}</h2><div class="meta"><span>${escape(meta.id)}</span><span>·</span><span>难度 ${meta.difficulty}/5</span>${meta.target_time_seconds === null ? '' : `<span>·</span><span>建议 ${meta.target_time_seconds} 秒</span>`}<span class="status ${escape(meta.status)}">${escape(statusText[meta.status])}</span></div>${meta.status !== 'published' ? '<div class="draft-notice">草稿预览：待人工审核。</div>' : ''}${meta.formulas.map(formula => `<div class="formula-box">${math(formula.latex)}</div>`).join('')}<nav class="anchor-nav" aria-label="文章目录"><a href="#section-0" data-anchor="section-0">识别特征</a><a href="#section-2" data-anchor="section-2">数学推导</a><a href="#section-4" data-anchor="section-4">典型例题</a><a href="#section-5" data-anchor="section-5">边界与反例</a></nav><div class="article">${article(node.body)}</div>`;
    const rules = (meta.rules || []).map(rule => `<h3>${escape(rule.title)}</h3><p>${escape(rule.statement)}</p>`).join('');
    const formulaPanel = f ? `<h2>公式速记</h2><div class="formula-box">${math(f.latex)}</div><button class="button" id="copy">复制 LaTeX</button><h3>适用条件</h3><ul>${f.conditions.map(c=>`<li>${escape(c)}</li>`).join('')}</ul>` : '';
    $('#context').innerHTML = `${formulaPanel}${rules ? `<h2>解题规则</h2>${rules}` : ''}${meta.id === 'QR-CMB-02-001' ? diagram() : ''}<hr><h2>关联题目</h2>${q ? `<p class="question">${escape(q.stem)}</p><p class="source">${q.source.verified ? '来源已核实' : (q.source.type === 'original' ? '原创练习 · 草稿' : '来源未核实 · 整理题')}</p>` : '<p>暂无关联题目</p>'}`;
    $('#content').querySelectorAll('[data-anchor]').forEach(a => a.onclick = event => { event.preventDefault(); document.getElementById(a.dataset.anchor)?.scrollIntoView(); });
    if ($('#copy')) $('#copy').onclick = async () => { try { await navigator.clipboard.writeText(f.latex); toast('已复制 LaTeX'); } catch (_) { toast('无法自动复制，请从知识源文件复制'); } };
    const range = $('#n');
    if (range) {
      updateDiagram();
      range.oninput = () => {
        state.n = range.valueAsNumber;
        updateDiagram();
      };
    }
  }
  function toast(message) { const t=$('#toast'); t.textContent=message; t.style.display='block'; setTimeout(()=>t.style.display='none',2200); }
  function toggleDrafts() {
    state.drafts = $('#show-drafts').checked;
    const current = nodes.get(state.selected);
    showNode(eligible(current) ? current : resolveNode());
  }
  $('#show-drafts').onchange = toggleDrafts;
  const search = $('#search');
  search.oninput = e => {
    if (e.isComposing) return;
    state.query = search.value.trim().toLowerCase();
    tree();
  };
  search.oncompositionend = search.oninput;
  search.onkeydown = e => {
    if (e.key !== 'Enter' || e.isComposing || !state.query) return;
    const results = $('#tree').querySelectorAll('[data-node]');
    if (results.length === 1) select(results[0].dataset.node);
    else results[0]?.focus();
  };
  $('#theme').onclick = () => { const dark = document.body.classList.toggle('dark'); storage.set('xingce-theme',dark ? 'dark':'light'); $('#theme').setAttribute('aria-label',dark?'切换为浅色主题':'切换为深色主题'); };
  if (storage.get('xingce-theme') === 'dark') { document.body.classList.add('dark'); $('#theme').setAttribute('aria-label','切换为浅色主题'); }
  document.addEventListener('keydown',event => { if (event.key === '/' && !/INPUT|TEXTAREA/.test(document.activeElement.tagName)) {event.preventDefault(); $('#search').focus();} });
  window.addEventListener('hashchange', () => {
    const node = resolveNode();
    if ((node?.meta.id ?? null) !== state.selected) showNode(node);
  });
  showNode(resolveNode());
})();

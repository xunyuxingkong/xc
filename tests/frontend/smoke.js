// 在无浏览器环境下验证首屏、草稿隔离、搜索和公式生成；不替代真实浏览器测试。
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const path = require('path');
const root = path.resolve(__dirname, '../..');
const elements = new Map();
const browserEvents = new Map();
function element(selector) {
  if (!elements.has(selector)) elements.set(selector, {
    innerHTML:'', textContent:'', value:'', checked:false, style:{}, dataset:{},
    classList:{toggle(){return false},add(){}}, setAttribute(){}, querySelectorAll(){return []},
    focus(){}, addEventListener(){},
  });
  return elements.get(selector);
}
const location = {hash:'#QR-CMB-02-001'};
const sandbox = {
  window:{addEventListener(name, callback){browserEvents.set(name, callback)}},
  document:{querySelector:element, addEventListener(){}, body:element('body'), activeElement:{tagName:'BODY'}},
  localStorage:{getItem(){return null},setItem(){}}, location,
  history:{
    replaceState(_state, _title, url){location.hash = url},
    pushState(_state, _title, url){location.hash = url},
  }, navigator:{}, console, setTimeout(){}, decodeURIComponent,
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(root,'frontend/data.js'),'utf8'),sandbox);
vm.runInContext(fs.readFileSync(path.join(root,'frontend/app.js'),'utf8'),sandbox);
assert.match(element('#content').innerHTML,/暂无已发布的知识节点/);
assert.doesNotMatch(element('#content').innerHTML,/草稿预览：/);
element('#show-drafts').checked = true;
element('#show-drafts').onchange();
assert.match(element('#content').innerHTML,/等差数列两次选取和值相等/);
assert.match(element('#content').innerHTML,/草稿预览/);
assert.match(element('#content').innerHTML,/<mfrac>/);
assert.equal(element('#same-sum').value, '19');
const range = element('#n');
for (const [n, total] of [[4, '44'], [10, '670'], [1, '1']]) {
  range.valueAsNumber = n;
  range.oninput();
  assert.equal(element('#same-sum').value, total);
  assert.equal((element('.bars').innerHTML.match(/class="bar"/g) || []).length, 2*n-1);
}

const search = element('#search');
const tree = element('#tree');
const branches = [
  {dataset:{branch:'TRV'}, open:true},
  {dataset:{branch:'CMB'}, open:true},
];
const result = {dataset:{node:'QR-ENG-01-002'}, focus(){}, addEventListener(){}, getClientRects(){return []}};
tree.querySelectorAll = selector => selector === '[data-branch]' ? branches : [result];
search.value = '工程问题';
search.oninput({});
assert.match(element('#tree').innerHTML,/两人合作/);
search.value = '两人合作';
search.oninput({});
search.onkeydown({key:'Enter', isComposing:true});
assert.equal(location.hash, '#QR-CMB-02-001');
search.onkeydown({key:'Enter'});
assert.match(element('#content').innerHTML,/两人合作/);
assert.equal(location.hash, '#QR-ENG-01-002');
location.hash = '#QR-CMB-02-001';
browserEvents.get('hashchange')();
assert.match(element('#content').innerHTML,/等差数列两次选取和值相等/);
search.value = '';
search.oninput({});
assert.match(tree.innerHTML, /data-branch="TRV" open/);
search.value = '不存在的内容';
search.oninput({});
assert.match(element('#tree').innerHTML,/没有匹配/);
element('#show-drafts').checked = false;
element('#show-drafts').onchange();
assert.match(element('#content').innerHTML,/暂无已发布的知识节点/);
console.log('前端逻辑检查通过：空状态、草稿隔离、公式、图示和搜索。');

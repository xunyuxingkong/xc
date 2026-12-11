# 0024 · D2 多维浏览与原卷阅读

- 日期：2026-12-11
- 阶段：D2（A 负责，P0）
- 基线：D1 完成（`0023-d1-contract-and-import.md`，G1 契约包 `snapshots/contracts/g1-d1/`）
- 状态：D2-01 至 D2-05 已实现并通过真实测试；未验证项见第 4 节

## 1. 本次范围

| 任务 | 交付 | 落点 |
|---|---|---|
| D2-01 | 原卷轴：考试→地区→年度→批次/卷型→卷→题位；按卷阅读保留缺题、材料、图形选项与来源；解析默认折叠；预览不创建 attempt | `xc/learning/browse.py`、`xc/paper_panel.py` |
| D2-02 | 题目与原卷题位双向互跳；同一逻辑题跨卷题位单独列出（不合并）；方法与反例分区；题次与独立题数分开显示 | 同上 + `xc/question_bank_panel.py`、`Repository.question_occurrences` |
| D2-03 | 深度解析 L0–L8 按层展开、参考解析与自研解析分开、审核状态与来源显式、材料/图片按题位加载 | `browse.slot_markdown`、`paper_panel` |
| D2-04 | Obsidian 派生视图生成器：默认 dry-run、仅替换带生成标识的文件、两阶段原子替换、陈旧视图清理、缺图报告、逐题投影可选、过期视图报告 | `scripts/export_obsidian_views.py` |
| D2-05 | 同 revision 下的 Qt 与投影验证：主题切换、键盘翻题位、筛选恢复、长卷 120 题位、缺图提示、空态、旧模块树回退 | `tests/desktop/test_paper_browse.py`、`tests/data/test_d2_export.py` |

## 2. 关键决策

1. **原卷轴放进「题库」页，不新建主页面。** `QuestionBankPanel` 内部加一层浏览轴（`按题目` / `按原卷`），外部 API（`reload`、`show_question`、`detail`、`questions`）完全不变，既走通了 D2-01 的「复用现有题库」，也没有改动既有入口与既有测试。工作台里的「关联练习」实例用 `papers=False`，避免在知识范围里出现原卷轴。
2. **`BrowseScope` 是包装层，不替换 `LearningScope`。** 五轴（paper/module/knowledge/method/variation）统一成 `axis + 若干可选字段`，`learning()` 仍返回原 `LearningScope`，所以知识轴行为与旧逻辑一致；原卷轴不带 `module`，跨模块原卷不需要伪装成某个模块。
3. **题位在树上，且懒加载。** 展开某一卷才查询它的题位，避免一次加载几千题位；`paper_slots(limit=None)` 新增「取全部」语义，分页默认值不变，`limit=0` 仍按原规则拒绝。
4. **缺题不是缺卷。** 题位 `question_id=null` 时仍占位，阅读页显示原因并禁用「作答」；题目存在但未公开（例如草稿未勾选）显示「题目未公开」，不误报为缺题。卷没有题位记录时给出明确空态，不生成假题。
5. **答案安全在渲染层同样成立。** `slot_markdown` 只接收 `public_occurrence` / `public_question` 投影，从不读取 `answer_in_paper`、`option_key_map`、`correct_answer`；测试直接断言这三者不出现在阅读正文里。
6. **解析默认折叠，逐层可按需打开。** 折叠态只报层次名与份数；展开后可按 L0–L8 单选，`source_analysis` 标「参考解析」、`own_analysis` 标「自研解析」，非 `published` 追加「· 待审核」，有 `source_ref` 才写来源，不伪造来源。
7. **生成器只改自己的文件。** 判定标准是 front matter 里的 `xc_generated: true`；同名手写笔记进 `conflicts` 并保持原样；陈旧生成文件才会被删除；写入走临时文件 + `os.replace`；每次生成都带 `xc_revision` 与正文 `sha256`，便于识别过期视图。
8. **先全部落盘、再统一替换。** `apply` 先把所有笔记写成同目录 `.xc-tmp`，全部成功后才逐个 `os.replace`；任一环节失败立即删除临时文件并抛错，已生成的上一版保持原样，CLI 返回 1 并说明「上一版保持原样」。这样不会出现新旧混杂的一半状态。
9. **过期视图要能被指出，而不是悄悄留着。** `outdated()` 比对 front matter 的 `xc_revision` 与当前索引修订，Diff 与 `--json` 报告都会列出过期文件；索引变动后未重新生成的笔记会显式出现在报告里。
10. **逐题投影是可选轴。** `--per-question` 或 `--axis question` 才生成 `题目/<题目 ID>.md`，默认四轴不变。逐题笔记只含题干、选项、出处与知识位置，不含答案、本卷答案映射与解析正文——它是阅读投影，不是第二份权威题目副本。
11. **图片用相对路径，离线可读。** 笔记里的图片写作 `![](../../questions/assets/...)`（按笔记所在目录计算相对路径），不依赖 Obsidian 插件或网络；`Repository.asset_path` 校验失败的图不写入链接，改在正文里给「缺图」提示，Qt 阅读页同样显示这条提示，不静默丢图。
12. **私有生成目录不进索引与监听。** 生成目录 `knowledge/private/generated` 既不在 `knowledge_paths`（按模块目录 + 节点名匹配）里，也已从 `SourceWatcher` 的监听集合中排除，避免生成动作触发自身刷新。

## 3. 真实测试结果

| 项 | 结果 |
|---|---|
| `scripts/validate.py` | 通过：373 分类、29 节点、29 公式、14 方法、12 题 |
| `tests/data` | **265 PASS**（新增 D2：浏览/树/阅读文本/各轴范围 42、导出器 17） |
| `tests/math` | 25 PASS |
| `tests/desktop` | **64 PASS**（新增原卷阅读 17、watcher 私有目录 1） |
| 生成器 dry-run（真实资料根） | 已发布内容为空 → 只出 8 个导航文件；`--drafts --per-question` → 51 个文件（1 卷 + 29 节点 + 6 模块 + 12 题 + 3 索引），`outdated` 为空 |
| 真实窗口冒烟 | `python -m xc --root <隔离副本> --data-dir <临时> --smoke` → 17/17，索引修订 1 |
| G1 契约包 | `contract_package.py verify` 仍通过（D1 产物未被破坏） |

隔离方式：所有 Qt 与导入测试都在临时目录复制 `schemas/questions/knowledge` 后运行，`data/user.sqlite3` 未被任何测试读写。

## 4. 未验证项

- 真实 7575 题位规模下的树展开与逐题位阅读性能未测（Qt 侧只用 120 个缺题题位的长卷验证了分页与翻页；索引侧未做规模基准）。
- 真实 Obsidian Vault 内打开生成笔记、`[[节点 ID]]` 反链是否按预期解析未实机验证；只验证了生成内容、标识判定、两阶段替换、清理与过期报告。
- 过期视图目前只在 CLI 与 `--json` 报告里出现，客户端尚未显示「投影已过期」横幅（D2-05 的界面部分只覆盖阅读与筛选）。
- 图片懒加载按题位生效（只渲染当前题位），未验证大体量图片下的滚动行为。
- 未做 Xournal++ 并排编辑与本轮改动的联合回归。

## 5. 回退方法

- 界面：`QuestionBankPanel(papers=False)` 即恢复单一轴；或删除 `paper_browse` 的 tab 注册。
- 数据层：`Repository.question_occurrences` 与 `revision()` 是新增只读接口，删除不影响旧调用；`paper_slots(limit=None)` 不改变默认分页。
- 生成器：`--clear` 只删带生成标识的笔记；不运行即无副作用，默认 dry-run。
- 索引：`PROJECTION_VERSION` 未变，D1 的派生表与旧快照不受影响。

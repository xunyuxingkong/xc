# Windows 真机验收 24 项分类与门前执行记录（2026-12-22）

基线 `c898976`。清单原文 `docs/maintenance/windows-acceptance-checklist.md`，
记录自动化 `engineering/acceptance.py`（模板生成+校验，不推断状态）。
**本记录不宣称任何实机 PASS**：2026-12-17 曾有 18 PASS/6 NOT_RUN，
但那是旧基线旧环境，当前基线须重跑，不得沿用。

## 已执行（门前可自动项，2026-12-22 实测）

- PC 在线：DESKTOP-71KHIO9，Windows 11 26H2 build 26300.10251 x64，
  主屏 1920×1080、缩放 100%（scale_factor 1）。
- Obsidian 已安装；Python 3.9 (64-bit) 已安装；Xournal++ 不在已安装
  列表（便携版路径 `D:\Xournal++\xournalpp-1.3.8-windows-portable-AMD64\bin\xournalpp.exe`，
  2026-12-17 记录，实跑时须复核存在）。
- 客户端当前未运行（运行应用中无 python/xc）。
- PC 仓库 `engineering/` 核对：publication.py/cli.py/families 3 规格在；
  **acceptance.py 原缺失（远端有、PC 未同步），已补同步 2,973 B**。
- 正式根核对：`questions/analyses` 32 个文件、
  `knowledge/learning/strategies` 47 个文件（与 strategies 47 一致）。
- `data/user.sqlite3` 存在，1,785,856 B，2026-12-22 09:05 UTC 修改；
  哈希未取（不上传用户库），验收前备份+哈希由实跑流程在 PC 本地完成。
- VM 侧：acceptance 模板生成 24 项全 NOT_RUN，verify 校验通过
  （完整性/状态合法/结论一致）；publication checker 缺根实跑
  NOT_RUN exit=3，清单完整。

## 24 项分类

图例：A=可自动/文件级核查（已做或脚本可做）；C=Computer-use 可操作
普通窗口（需用户在场确认前台，Muse 不能抢前台、不能跑终端/.bat）；
U=必须用户动手（启动客户端、笔迹、断网、改名模拟、DPI 切换等）。

| ID | 项 | 类 | 门前状态/说明 |
|---|---|---|---|
| WIN-QT-01 | 冷启动 | U | 双击启动客户端.bat 后 C 可观察截图；启动本身 U |
| WIN-QT-02 | 导航切换 | C | 客户端开后可逐页点，截图存证 |
| WIN-QT-03 | 公式渲染 | C | 打开含公式页观察；离线部分见 ENV-01 |
| WIN-QT-04 | 答题流程 | U | 作答是真人行为，C 只观察记录，不代答 |
| WIN-QT-05 | 模考隔离 | U | 同上，须真人开考；C 可核搜索入口屏蔽 |
| WIN-QT-06 | 主题与缩放 | C+U | 主题/窗口缩放 C；改系统 DPI 须 U |
| WIN-QT-07 | 异常保存 | U | 只读目录模拟须 U 改权限，恢复亦 U |
| WIN-QT-08 | 关闭重开 | C+U | 关闭 C 可做，重开启动 U；记录保持 C 核 |
| WIN-XJ-01 | 打开草稿 | C | 客户端内点开，Xournal++ 窗口观察 |
| WIN-XJ-02 | 原生笔迹 | U | 鼠标/手写笔书写必须真人 |
| WIN-XJ-03 | 预览刷新 | C | 回客户端刷新观察 PNG 一致 |
| WIN-XJ-04 | 关闭重开 | C | 关/开 Xournal++ 观察笔迹保持 |
| WIN-XJ-05 | 双题独立 | C | 切题观察预览不串 |
| WIN-XJ-06 | 备份恢复 | C | 按钮操作可 C，属草稿数据须先确认可动 |
| WIN-XJ-07 | 缺失降级 | U | 改名/移走 exe 模拟须 U，验收后恢复 |
| WIN-OBS-01 | 打开 Vault | C | Obsidian 开 knowledge/ 观察文件树 |
| WIN-OBS-02 | 图谱 | C | 打开图谱观察 |
| WIN-OBS-03 | 反链跳转 | C | 点反链/WikiLink 观察 |
| WIN-OBS-04 | 题目投影 | C | 打开题目笔记核标签 |
| WIN-OBS-05 | 外部刷新 | C+U | 投影更新触发方视情况，观察刷新 C |
| WIN-ENV-01 | 离线 | U | 断网必须 U，恢复亦 U |
| WIN-ENV-02 | 中文/空格路径 | U | 复制项目+启动须 U（文件复制 A 可辅助） |
| WIN-ENV-03 | 普通权限 | A/C | 当前会话即普通权限运行证据，实跑时记录 |
| WIN-ENV-04 | 用户库未动 | A | 验收前后大小/哈希比对；哈希 PC 本地取，不上传 |

汇总：纯 A 1 项（ENV-04，另 ENV-03 半自动）；C 可主导约 11 项
（QT-02/03、XJ-01/03/04/05/06、OBS-01..04，及 QT-06/08、OBS-05 的
观察部分）；必须 U 参与约 10 项（QT-01/04/05/07、XJ-02/07、
ENV-01/02 及启动/DPI/权限类动作）。

## 实跑顺序建议（用户在场一轮约 30–45 分钟）

1. U 备份 user.sqlite3 并记哈希；双击启动客户端（QT-01）。
2. C 导航/公式/主题缩放（QT-02/03/06），U 作答与模考隔离（QT-04/05）。
3. Xournal++ 五项 C+笔迹 U（XJ-01..06），缺失降级 U 最后做（XJ-07）。
4. Obsidian 五项 C（OBS-01..05）。
5. 关闭重开（QT-08）；离线与中文路径（ENV-01/02）放最后，
   做完恢复网络与 exe 命名；ENV-04 收尾比对。
6. 记录填 `WIN-YYYYMMDD-HHMMSS.md`，`acceptance verify` 校验后推送；
   截图命名按清单，不截私人笔记/真实学习记录。

结论：NOT_RUN（24 项实机状态全未在当前基线执行；门前分类与
文件级核查已完成，缺口是用户在场一轮实跑）。

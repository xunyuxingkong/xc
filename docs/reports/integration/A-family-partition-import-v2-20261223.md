# A 题族分区注册表 v2 更新与正式根导入（2026-12-23）

扩样暂停。只记计数/哈希，不含题干/选项/答案。正式资格仍 0。

## 来源核验

- B v2 `family-partition-merged-v2-20261223.json` SHA256 `37bac7292a0294580c351d16c6a9b3a7daa1f03050fe4e9462ae900d15bbc243`，与交付一致；155 源、2,887 条、136 族、英文族 0。
- 分区计数：teaching 315 / training 1,156 / counterexample 927 / reserved 466 / duplicate_mate 16 / excluded_unknown 7；有效保留 460（466 − 053 误开 1 − 已曝光 2 − STAGE 占位 3）。
- 族名映射：14 改名保界 + 4 候选合并（资料综合类/工程合作/判断图形数量类/判断图形空间类），changed_entries 276；`数量工程合作类` 未盲并，待 B 定版。
- 053（定义要件）：保留行 3，误开 1 标 invalid_opened，主选/备选标签级未开有效仍 2。

## 转换处置

- 注册表 `family-partition-registry-v1` v2：`entries` 2,858（teaching 315 / training 1,156 / counterexample 927 / reserved 460），`excluded_entries` 29（invalid/STAGE 6 + excluded_unknown 7 + duplicate_mate 16），`pending_entries` 0；合计 2,887 无删行。原 46 条英文族 reserved 已入 entries。
- 不预置 `family_id`，由解析器按 `family::subfamily` 构造，避免与 subfamily 重复拼接。
- eligibility 归一：B 的描述性列表（如「密封核验后可作独立选法」）会被第 4 步角色门控判 `partition_ineligible`，归一前代码口径池仅 46（恰为 eligibility 为空的英文族行），原 414 反被挡。有效 reserved 行 eligibility 归一为 `valid`，原描述保留在 `eligibility_note`；密封/发布审核仍须另行通过，正式资格仍 0。
- 注册表 1,424,226 B，SHA256 `2999d2a47c8a870096f5f23df25d57ad597c56ec0f1d7fdcaa538971e8b6670c`。

## 导入与未见池验证

- 已写入正式根 `D:\文档\xc-data-root\knowledge\family-partition.json`，PC 回读大小 1,424,226 B 与注册表一致（回拉哈希通道暂时不可用，未做字节级复核）。
- 用现行代码（Repository + partition 角色门控）对注册表实测：映射 2,741 题；未见池 **460 题 / 130 族 / 155 个 family::subfamily 键**，46 条英文族保留已入池，总数与 B 有效保留 460 一致。
- 排除原因分布：training 1,116 / counterexample 794 / teaching 287 / multi_family 84；invalid/STAGE 题无 entries 行，角色未知不入池。
- 薄族仍在：保留 0 的 6 族、保留 2 的 3 族（含定义要件），未见复测须备补候选或停测，不回退凑数。

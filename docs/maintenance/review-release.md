# 本地提案审核

提案 JSON 包含 `title` 和 `files`，其中 `files` 将项目相对路径映射到对应文件的完整新内容。`python scripts/review_content.py stage <提案.json>` 显示差异并校验，添加 `--apply` 加入审核队列。`list` 查看队列，`inspect <ID>` 查看差异和错误。`approve <ID>` 与 `reject <ID>` 默认预览，添加 `--apply` 执行。桌面端「内容审核」复用同一服务。

写入前核对来源、适用条件、状态和差异。服务会检查路径与源文件哈希；人工审核和确认后才执行写入。跨文件写入会记录原件和预期哈希；意外退出后，客户端会提示在「内容审核 → 恢复中断事务」检查，明确确认后才回滚可恢复的文件。已被外部修改的文件不会由恢复流程覆盖。

命令行可运行 `python scripts/recover_transactions.py list` 和 `python scripts/recover_transactions.py inspect <事务ID>`，`rollback <事务ID>` 默认仅预览，加 `--apply` 才执行。使用独立资料或数据目录时，在子命令之前指定 `--root <资料目录> --data-dir <数据目录>`。清单不可读取或存在外部修改时，需要保留事务文件并人工检查；不要直接删除恢复记录。

如果文件写入完成但提案状态仍显示「写入待核对」，先处理未完成事务，再通过「核对中断提案」检查并确认状态。命令行使用 `python scripts/review_content.py reconcile <提案ID>` 预览，加 `--apply` 才更新状态；文件与提案前后状态不一致时不会自动改写状态。

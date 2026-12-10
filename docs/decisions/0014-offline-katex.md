# 离线公式卡渲染

日期：2026-12-10。采用 KaTeX 0.19.1 的官方 npm 发行包，下载时校验包的 SHA-512；JavaScript、CSS 和字体随项目分发，不依赖 CDN。代码许可证及字体 SIL OFL 1.1 和字体版权声明位于 `xc/assets/katex/`。

知识详情公式卡使用本地资源；公式以 Base64 数据传入，不能拼成可执行脚本。仅此受控页面启用 JavaScript；内容安全策略禁止网络和任意文件资源，KaTeX 使用 `trust: false`、宏展开和尺寸限制。错误公式显示源码；单条或总量超过上限时提示使用「复制 LaTeX」。资源不可用时回退到既有 MathML 子集。Windows 打包脚本会携带资源。

早期公式卡的真实 Qt WebEngine 测试记录包含矩阵、错误公式回退和输入隔离。后续把知识正文、题干、解析、材料及公式速查接入同一离线 KaTeX 渲染。Markdown 禁用原始 HTML，链接经知识索引解析，图片只从明确允许的路径或快照加载。渲染器退出、资源缺失或文档超过大小限制时，Qt 显示保留 LaTeX 的正文并支持复制原始 Markdown。当前受限会话的 WebEngine 在最小 HTML 页面也异常退出，真实渲染两项尚未通过，详见 0015。

上游资料：[KaTeX 安全选项](https://katex.org/docs/security)、[KaTeX 许可](https://github.com/KaTeX/KaTeX/blob/main/LICENSE)、[SIL 字体许可](https://openfontlicense.org/open-font-license-official-text/)。

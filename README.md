# FloeScholar — macOS 本地学术文献阅读与 AI 研究工作台

**FloeScholar** 是一款面向 macOS 科研与精读场景的原生桌面文献阅读器（1:1 复刻 ReadArc 极简高效体验，并强化了**文献库多级文件夹分类**与**分栏两侧句子级双向同步高光**）。

## 界面预览

![FloeScholar 功能演示](assets/screenshots/demo.gif)

<table>
  <tr>
    <td align="center" width="50%">
      <img src="assets/screenshots/01-library.png" alt="文献库与多级文件夹" width="100%" /><br />
      <sub><b>文献库与多级文件夹</b> — 封面网格、多级分类树、递归计数与彩色标签</sub>
    </td>
    <td align="center" width="50%">
      <img src="assets/screenshots/02-reader-split.png" alt="原版对照双栏阅读与 AI 侧栏" width="100%" /><br />
      <sub><b>原版对照双栏阅读</b> — 2x Retina PDF + 坐标锚定译文镜像与 AI 对话侧栏</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="assets/screenshots/03-discover.png" alt="找论文多源检索工作台" width="100%" /><br />
      <sub><b>「找论文」多源检索</b> — 左列表 · 右详情面板，直连 arXiv / 谷歌学术 / 知网等</sub>
    </td>
    <td align="center" width="50%">
      <img src="assets/screenshots/04-career-3d.png" alt="学术阅读生涯与 3D 知识图谱" width="100%" /><br />
      <sub><b>学术阅读生涯</b> — 可旋转 3D 研究主题知识图谱、近 14 日精读节奏与投入排行</sub>
    </td>
  </tr>
</table>

## 核心特性

1. **Apple 原生 + OpenGlass UI 液态玻璃、物理弹簧动效、多级文件夹与 AI 自动归类**
   - 原生窗口底层采用 `NSVisualEffectView` 实时透景，前端集成 `open-glass-ui` 光学材质系统（`clear` / `regular` / `frosted` 三层材质、方向光镜面棱边、折射高光与 WCAG AA 对比度保护）及 `framer-motion` 物理阻尼弹簧动效。
   - 左侧支持「合集（全部 / 待读 / 在读 / 已读）」、「多级文件夹（悬停单行按需显隐新建子文件夹/重命名/删除操作、色标、拖拽归类、父文件夹递归计数）」与「标签」；「未分类」视图支持 **AI 自动归类整理**（AI 按主题建议并创建多级子文件夹预览确认后一键归档）。
   - 支持封面网格与列表双视图、继续阅读横卡、置顶排序、编辑信息（OpenAlex / arXiv 自动补全）及多篇笔记对比（比较笔记）；单页短文档阅读后自动标记为「已读」。

2. **四大阅读视图、精准选词与 Antigravity 式框选批注耦合**
   - **原版对照（分栏）**：左侧渲染 2x Retina 高清原版 PDF，右侧渲染按坐标锚定并 2D 防重叠对齐的中文译文镜像页；完整翻译漏句自动检测补齐，分栏悬停同步句子高光可在「设置 -> 通用」按需开启。
   - **全视图框选批注耦合 AI**：阅读器右上角精简三键直控（底色、框选批注、侧栏开关），在全部 4 种视图均可框选公式、图表或段落并原位填写批注，一键加入右侧 AI 多上下文胶囊托盘；发送后在用户气泡上方显示可展开的 `Comment N` 详情胶囊卡片。
   - **流式双语 / 原版 PDF / 译文镜像**：顶部自带 `AI · 论文摘要` 三句话卡片，支持轻量编辑模式与 macOS 原生全屏顶部安全区完美适配。

3. **底层双通道排版、完整句级翻译与多源文献检索**
   - **arXiv 论文 / 普通双栏 PDF**：自动提取原生 LaTeX 公式并离线缓存，本地版面推断引擎支持段落缩进切分、三线表逐格译、跨栏断句拼接与自动跳过 `References`。
   - **左列表 · 右详情「找论文」工作台**：取消预设热门主题干扰，支持点击分段数据源胶囊即时切换检索（全部来源、谷歌学术、中国知网中文库、arXiv、Semantic Scholar、PubMed），右侧固定详情检视面板直接展示完整摘要、作者机构、DOI、BibTeX 与官网直达入口。

4. **简洁分部词性词典、多模态 AI 对话、自定义风格/全局规则与富媒体笔记**
   - 选词气泡每次切换独立重置输入状态、紧凑单行操作栏不换行；离线英汉词典按词性分行简明释义（如 `n. 词义1；词义2`）。
   - AI 对话支持上传图片（Vision）及 PDF/TXT/MD 附件；输入框旁自带**动态模型上下文剩余容量圆环**；回复完整渲染 LaTeX 公式与 Markdown 表格；支持用户自定义讲解风格、配置最高优先级注入上下文的**全局 AI 规则**，并允许在对话中指挥 AI **读取或自动写入本地笔记**；`⌘K` 搜索框回车仅做本地跳转，点击「问 AI」才触发模型提问。
   - 「笔记」面板支持「渲染预览 / 编辑 Markdown」切换，`AI 生成笔记` 支持嵌入论文核心插图、LaTeX 公式、对比表格及内联 SVG 结构示意图（纯内存生成、不留任何临时脚本）。

5. **「学术阅读生涯」可视化统计、3D 空间思维脑图与本地化**
   - 新增「阅读生涯」专页：活跃阅读每 15 秒心跳累加时长，累计高亮与 AI 提问总次数**持久化保留**（删除单条高亮或会话不缩水）；完整展示已完读论文数与完成率圆环、累计专注时长、连续阅读天数（Streak）、53 周日期阅读时长热力图（含每日论文列表悬停浮窗）、**可拖拽旋转的 3D 空间纵深关键词思维脑图**、**四维洞察 + 高峰柱状图「近 14 日精读节奏」**与精读排行。
   - 支持 SiliconFlow、DeepSeek、OpenAI、Anthropic、Google Gemini、OpenRouter、兼容中转网关及本机 Ollama / LM Studio 一键拉取模型列表与纯 Token 统计，所有数据本地存储在 `~/Library/Application Support/FloeScholar`。

## 目录结构

- `backend/` — FastAPI 后端、双通道 PDF/arXiv 版面引擎、学术分句器、离线词典与多模型网关
- `frontend/` — React + TypeScript + PDF.js + KaTeX 桌面前端
- `macos-app/` — Swift 6 (`AppKit` + `WebKit`) 原生 macOS 窗口壳与 PDF 文件关联
- `scripts/` — 图标生成、示例论文初始化、一键打包签名脚本 `build_macos_app.sh`
- `tests/` — 核心算法与路由单元测试 / 集成测试

## 下载与安装（macOS Apple Silicon）

1. 前往 [Releases](../../releases) 页面下载 `FloeScholar-1.0.0-macOS-arm64.dmg`（以及可选的 `.sha256` 校验文件）。
2. 双击打开 DMG 镜像，将 `FloeScholar.app` 拖入 `Applications` 目录。
3. 独立安装包内置 Python 后端运行时，无需配置本地环境；当前版本采用本地 Ad-hoc 签名未经过 Apple 公证，首次启动如遇系统安全提示，请在终端执行：
   ```bash
   xattr -cr /Applications/FloeScholar.app
   ```
   或在「系统设置 -> 隐私与安全性」中点击「仍要打开」。

## 开发、测试与打包命令

```bash
# 运行后端单元测试与集成测试
python3 -m unittest discover -s tests -v

# 构建并签名独立原生 macOS 应用与 DMG 安装包 (dist/FloeScholar.app & dist/FloeScholar-1.0.0-macOS-arm64.dmg)
bash scripts/build_dmg_installer.sh

# 仅构建开发模式应用包（依赖本地 Python 环境）
bash scripts/build_macos_app.sh --dev
```

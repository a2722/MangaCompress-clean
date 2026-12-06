# Changelog

本项目从 0.1.0 开始记录。每次改动都会写在这里；较大更新同时更新 README.md。

## 0.2.3 — 2026-12-06

### Fixed
- **CLI 不传 `--out` 时也会执行原名换名**。之前换名只在 GUI 层，agent 调用 `run_cli.py` 仍会得到 `_compressed` 输出；现在换名逻辑在 engine，GUI/CLI 共用。
- 停止/续传时上一轮的 `_ads_report.csv` 不再被当成普通文件复制进输出目录。

### Changed
- CLI 默认：不传 `--out`，或 `--out` 正好等于默认的 `<src>_compressed` → 成功后 `Book`（压缩版）+ `Book_original`（原版）；其他自定义 `--out` → 输出到指定目录且不自动改名。
- 新增 `--adopt-original-name` / `--no-adopt-original-name`，可强制开启/关闭换名。
- 换名与广告隔离目录改名的共用逻辑移到 `mangacompress/naming.py`。
- README 的克隆地址暂时指向临时仓库 `MangaCompress-clean`；旧名释放后改回。

## 0.2.2 — 2026-12-06

### Changed
- **`_ads_report.csv` 默认改到源文件夹**，不再放在输出文件夹：
  - 默认「完成后用原名」：`Book_original\_ads_report.csv`（`Book` 压缩目录不再带 CSV）
  - 关闭原名：`Book\_ads_report.csv`（`Book_compressed` 不再带 CSV）
  - CLI：`<src>\_ads_report.csv`，输出目录不再带 CSV
- 新增 `--report-dir`，可手动指定 CSV 目录；默认仍是源文件夹。
- GUI 完成换名后，报告路径同步指向 `Book_original\_ads_report.csv`。

## 0.2.1 — 2026-12-06

### Changed
- **完成后默认改用原名**：处理时仍写入 `Book_compressed`，成功后改成 `Book`（压缩版）；原版保留为 `Book_original`。可在设置页关闭，恢复旧的 `Book_compressed` 行为。
- 停止/失败时不改名：原目录保持原名，输出仍在 `_compressed`，继续任务后可正常续传。
- `_ads_report.csv` 随输出目录一起改名，最终位于 `Book\_ads_report.csv`；广告隔离目录也会同步改名为 `Book_ads_quarantine`。
- 完成日志和广告报告日志在改名后使用最终路径。

### Added
- 设置项「完成后用原名（原版保留 _original）」，默认开启。

## 0.2.0 — 2026-12-03

### Changed
- **界面重做为 PyQt5**：采用 Fluent（浅色）/ devtool（深色）双主题，跟随系统或手动切换。
- 顶部品牌栏 + 任务/设置标签页 + 底部状态栏；任务表、日志控制台、统计卡片全部重绘。
- 设置页改为滚动卡片布局：压缩预设、广告页检测、使用习惯、关于。
- 原生 Qt 拖放取代 tkinterdnd2；拖入文件夹仍然自动开始，无「开始」按钮。
- 版本号更新为 0.2.0。

### Added
- 任务统计卡片：任务总数 / 正在压缩 / 已完成 / 已节省。
- 日志级别筛选、搜索、复制、清空与自动滚动开关。
- 右键菜单：打开输出目录、资源管理器定位、重试、移除、复制路径。
- 双击任务行打开输出目录；完成后可自动打开输出或闪烁任务栏提醒（可关）。
- Toast 提示、快捷键（Ctrl+O / Delete / Ctrl+1 / Ctrl+2 / Ctrl+L / Ctrl+Shift+C）。
- 窗口几何与分隔条位置记忆；设置 300ms 防抖自动保存（原子写入）。
- 广告样图数量与文件名展示、样图点击选择/拖入/清空。

### Fixed
- 停止任务时总体进度不再误跳到 100%，改为按实际已处理页数显示。
- 窗口/任务栏图标与主题切换按钮改为代码绘制，深浅色下都清晰可见。

### Removed
- Tkinter 布局文件 `gui_ui.py` 与 `tkinterdnd2` 依赖。

## 0.1.1 — 2026-12-03

### Changed
- **移除「开始压缩」按钮**：拖入/选择文件夹后立即自动开始；运行中继续拖入会自动排队。
- 停止 / 继续 / 打开输出目录移到顶部工具栏，修复窗口较小时底部按钮被裁切的问题。
- 布局压缩：拖拽区、任务列表、广告区、参数区、日志区重新排布，日志区自适应剩余高度。
- 标题栏显示版本号（v0.1.1）。
- 停止后可点「继续」或重新拖入文件夹恢复，断点续传不受影响。

### Added
- `CHANGELOG.md`，后续版本更新记录在这里。
- 队列循环：运行中可以继续添加文件夹，自动按顺序处理。

### Removed
- 底部「开始压缩」按钮及对应底部按钮行。

## 0.1.0 — 2026-12-03

### Added
- 初始版本：GUI 拖拽、批量压缩、多进程并发、断点续传。
- 压缩：长边上限、彩色/灰度 JPEG 质量、PNG/WebP 转 JPEG、伪黑白转灰度、压不小保留原格式。
- 广告检测：二维码、样图 dHash + pHash、重复页、空白页。
- 广告处理：只报告 / 移到隔离文件夹 / 删除，输出 `_ads_report.csv`。
- 命令行入口 `run_cli.py`。

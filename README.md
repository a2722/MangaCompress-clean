# MangaCompress

漫画 / 本子文件夹批量压缩工具，带 GUI、拖拽、多进程并发、断点续传和**广告页检测**。

当前版本：**0.2.3**（更新记录见 [CHANGELOG.md](CHANGELOG.md)）。

> 临时仓库地址：`https://github.com/a2722/MangaCompress-clean`（旧 `MangaCompress` 处于 GitHub 删除保留期，名字释放后改回）。

> A Windows GUI/CLI batch manga image compressor: drag & drop folders, JPEG re-compression with grayscale detection, resume support, and ad-page detection (QR code + perceptual hashes).

## 功能

- **拖入文件夹即自动开始压缩**，运行中继续拖入会自动排队；无需点开始按钮
- 处理时先写 `<文件夹名>_compressed`；成功后把压缩结果换回 `<文件夹名>`，原版保留为 `<文件夹名>_original`（可在设置页关闭，恢复旧的 `_compressed` 结果）
- 处理中停止或失败时不会改原目录名：原版仍在原名，输出保留在 `_compressed`，可继续续传
- 多进程并发（默认 12），批量处理几万张图
- 长边上限、JPEG 质量可调；PNG / WebP / BMP / TIFF 统一转 JPEG
- 自动识别伪黑白扫描并转灰度（体积大幅下降）
- 压不小就保留原文件/原格式，避免越压越大
- 断点续传：中断后再次开始会跳过已完成文件
- 广告页检测：
  - 二维码（OpenCV，兼容 ECI 编码）
  - 用户提供的广告样图 → **dHash + pHash 感知哈希**匹配
  - 多章节重复页、近乎全白的空白页
- 广告处理方式：只报告 / 移到隔离文件夹 / 直接删除
- 输出 `_ads_report.csv` 清单（默认放在源文件夹）

## 环境要求

- Windows 10 / 11
- Python 3.11（PyQt5 5.15.2）
- 依赖见 `requirements.txt`（PyQt5 / Pillow / numpy / opencv-python）

## 安装

```bat
git clone https://github.com/a2722/MangaCompress-clean.git
cd MangaCompress
py -3 -m pip install -r requirements.txt
```

## 启动

### 无控制台（推荐）

```powershell
powershell -ExecutionPolicy Bypass -File install_shortcut.ps1
```

会在桌面创建 `MangaCompress.lnk`，双击直接出界面，没有黑窗。

也可以直接双击 `launch.vbs`，或：

```bat
pythonw run_gui.py
```

### 普通方式（带控制台，便于看日志）

```bat
py -3 run_gui.py
```

### 命令行

```bat
:: 默认原名：Book 是压缩版，Book_original 是原版
py -3 run_cli.py --src "D:\comics\example" --workers 12 --ad-mode report

:: 自定义输出目录 + 仍然换回原名
py -3 run_cli.py --src "D:\comics\example" --out "D:\comics\tmp_out" --adopt-original-name

:: 自定义输出目录，不换名
py -3 run_cli.py --src "D:\comics\example" --out "D:\comics\example_small" --no-adopt-original-name
```

参数：

```
--src --out --workers --max-edge --qc --qg
--ad-mode none|report|move|delete
--samples --dhash-thr --phash-thr
--no-qr --no-samples --state-dir --stop-file --report-dir
--adopt-original-name / --no-adopt-original-name
```

CLI 默认行为：

- **不传 `--out`**：处理完成后把结果换回原名，`Book` 是压缩版，原版保留为 `Book_original`
- **`--out` 显式指向默认的 `<src>_compressed`**：同样按默认换名
- **`--out` 指向其他自定义目录**：输出到该目录，不自动改名（保持显式输出语义）
- 想强制换名/关闭换名：`--adopt-original-name` / `--no-adopt-original-name`
- CSV 默认写到源文件夹（`<src>\_ads_report.csv`），可用 `--report-dir` 覆盖

GUI 也使用同一套 engine 换名逻辑。

## GUI 使用

界面为 PyQt5 双主题（跟随系统 / 浅色 / 深色），顶部 **任务 / 设置** 两个标签页。

1. 把漫画文件夹拖进拖拽区（可多个）——**拖入即自动开始**，运行中拖入会排队
2. 设置页里把确认是广告的图片拖进黄色样图区（也可点击选择）→ 自动算感知哈希
3. 压缩参数、广告处理方式、主题等在 **设置** 页调整，改动自动保存
4. 需要暂停点「停止」；之后点「继续」或重新拖入文件夹即可断点续传
5. 双击任务行打开输出目录；右键可重试 / 移除 / 复制路径 / 资源管理器定位
6. 完成后默认：`Book` 是压缩版，`Book_original` 是原版备份；`_ads_report.csv` 默认放在原版备份（源文件夹）里，压缩后的 `Book` 不再带 CSV
7. 设置页「使用习惯 → 完成后用原名」可关闭该行为；关闭后仍输出到 `Book_compressed`
8. 需要重新压缩时，请拖入 `Book_original` 原版备份；不要重复拖入已经压缩好的 `Book`

常用快捷键：

| 快捷键 | 功能 |
|---|---|
| Ctrl+O | 添加文件夹 |
| Delete | 移除选中任务 |
| Ctrl+1 / Ctrl+2 | 任务 / 设置 |
| Ctrl+L | 聚焦日志搜索 |
| Ctrl+Shift+C | 复制当前可见日志 |

输出示例：

```
D:\comics\example                    (压缩结果，默认使用原名)
D:\comics\example_original           (原版备份)
D:\comics\example_original\_ads_report.csv  (广告报告)
```

关闭「完成后用原名」后：

```
D:\comics\example                    (原目录，未改动)
D:\comics\example\_ads_report.csv    (广告报告)
D:\comics\example_compressed         (压缩结果，无 CSV)
```

## 压缩参数

| 项 | 默认值 |
|---|---|
| 长边上限 | 2000 px（Lanczos） |
| 彩色 JPEG | quality 82，4:2:0，progressive |
| 灰度 JPEG | quality 85 |
| 小 JPEG | ≤300KB 且长边不超限时原样复制 |
| 并发 | 12 个进程 |
| 元数据 | 去除 |

参考：iPhone 16 竖屏满宽约 1179 px；2000 px 长边对应约 0.5–1 MB/页，日常阅读几乎无感。想更小用 `--max-edge 1600 --qc 78`，想更清晰用 `--max-edge 2400 --qc 86`。

## 广告检测原理

### 二维码

OpenCV `QRCodeDetector` 检测二维码**图案**，不依赖二维码文字内容（ECI 编码也能识别）。单信号误报可能偏高，建议配合样图哈希。

### 样图感知哈希

把确认是广告的图片拖入 GUI，程序计算：

- **dHash（64-bit）**：对缩放、重压缩稳健
- **pHash（64-bit，DCT）**：对亮度/压缩更稳

匹配条件（可调）：`dHash 汉明距离 ≤ 6` 或 `pHash ≤ 10`。

> 为什么不用 MD5：同一条广告在不同书里通常会被重新压缩、缩放、换格式，文件哈希必然不同；感知哈希才能跨文件匹配。

样图保存在 `%LOCALAPPDATA%\MangaCompress\ad_samples.json`，后续压缩其他文件夹可直接复用。

### 其他信号

- **重复页**：同一个感知哈希在多个章节/文件夹重复出现
- **空白页**：接近全白的页面

### 处理方式

| 模式 | 行为 |
|---|---|
| 只报告（默认） | 只写 `_ads_report.csv` |
| 移到隔离文件夹 | 移到同级 `<输出>_ads_quarantine`，保留目录结构，可手动还原 |
| 直接删除 | 从压缩库删除 |
| 关闭 | 不做广告检测 |

报告列：`action, reasons, qr, hash_hit, hash_d, hash_p, recurring, blank, out_rel, rel, out_size`

### 报告文件 `_ads_report.csv`

- **位置**：源文件夹根部（不是输出文件夹）。默认「完成后用原名」时是 `Book_original\_ads_report.csv`；关闭后是 `Book\_ads_report.csv`。CLI 默认在 `<src>\_ads_report.csv`，可用 `--report-dir` 覆盖。
- **内容**：只列**疑似广告 / 重复页 / 空白页**，不是所有页面；没有命中时只有表头。
- **作用**：人工审阅清单/审计记录；默认「只报告」不会移动或删除任何页面。
- **`reasons`**：`QR`、`hash(d=..,p=..)`、`recurring`、`blank` 的组合。
- **`action`**：报告模式为空；移到隔离文件夹为 `moved`；直接删除为 `deleted`；处理失败为 `error: ...`。
- **隔离目录**：移动模式为同级 `<输出名>_ads_quarantine`，例如默认命名下是 `Book_ads_quarantine`。
- **关闭广告检测**（`--ad-mode none` / 设置里选关闭）时不会生成该 CSV。

## 断点续传与配置

状态、样图、设置都在：

```
%LOCALAPPDATA%\MangaCompress\
├─ ad_samples.json
├─ settings.json
└─ state\
```

再次处理同一个源目录会按状态跳过已完成文件。修改压缩参数或样图会使用新的状态（重新处理）。

## 目录结构

```
MangaCompress/
├─ launch.vbs              无控制台启动
├─ install_shortcut.ps1    创建桌面快捷方式
├─ run_gui.py              GUI 入口
├─ run_cli.py              CLI 入口
├─ requirements.txt
├─ README.md
├─ CHANGELOG.md            版本更新记录
├─ LICENSE                 MIT
├─ mangacompress/
│  ├─ config.py            默认参数/路径
│  ├─ utils.py             长路径/日志/进度
│  ├─ hashing.py           dHash / pHash / 样图存储
│  ├─ planner.py           扫描/命名/建目录
│  ├─ naming.py            完成后换回原名 / 原版备份
│  ├─ imageworker.py       单图分析 + 压缩（工作进程）
│  ├─ state.py             断点续传状态
│  ├─ ads.py               广告报告 / 隔离 / 删除
│  ├─ engine.py            编排
│  ├─ cli.py               命令行参数
│  ├─ jobrunner.py         GUI 子进程控制
│  ├─ gui.py               兼容入口（转发到 ui.app）
│  └─ ui/
│     ├─ theme.py          双主题 token / QSS / 系统深浅色
│     ├─ widgets.py        卡片、拖拽区、任务表、日志、状态栏等
│     ├─ pages.py          任务页 / 设置页
│     ├─ window.py         主窗口、导航、快捷键、几何记忆
│     └─ app.py            GUI 控制器 / 队列 / 子进程 / 持久化
```

## 隐私

- 全部处理在本地完成，**不联网、不上传任何图片**
- 状态/样图/设置只写入 `%LOCALAPPDATA%\MangaCompress\`
- 源码中不包含账号、密钥、IP 或用户目录

## 免责声明

请只处理你拥有版权或已获授权的内容。本工具仅做本地图像处理，不对内容来源负责。

## License

MIT

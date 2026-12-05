# -*- coding: utf-8 -*-
"""Task and settings pages."""
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
                             QLabel, QPushButton, QSpinBox, QCheckBox,
                             QComboBox, QFileDialog, QScrollArea, QSplitter,
                             QSizePolicy)

from .. import __version__
from .widgets import (Card, DropZone, SampleDropZone, StatCard, JobTable,
                      LogView, SegmentedControl)

AD_MODES = {
    "report": "只报告（推荐）",
    "move": "移到隔离文件夹",
    "delete": "直接删除",
    "none": "关闭广告检测",
}
_LEGACY_AD_MODES = {text: key for key, text in AD_MODES.items()}
QUALITY_PRESETS = {
    "high": (2400, 88, 90),
    "balanced": (2000, 82, 85),
    "small": (1600, 74, 78),
}


def normalize_ad_mode(value):
    """Accept both the new internal keys and the old display strings."""
    value = str(value or "")
    if value in AD_MODES:
        return value
    return _LEGACY_AD_MODES.get(value, "report")


def _int(value, default, low=None, high=None):
    try:
        number = int(value)
    except Exception:
        number = int(default)
    if low is not None:
        number = max(low, number)
    if high is not None:
        number = min(high, number)
    return number


def _bool(value, default=False):
    if isinstance(value, bool):
        return value
    if value is None:
        return bool(default)
    if isinstance(value, str):
        return value.strip().lower() not in ("0", "false", "no", "off", "")
    return bool(value)


def _theme_pref(value):
    value = str(value or "auto").strip().lower()
    if value in ("auto", "fluent", "devtool"):
        return value
    if value in ("light", "dark"):
        return "fluent" if value == "light" else "devtool"
    return "auto"


class TaskPage(QWidget):
    chooseFolderRequested = pyqtSignal()
    removeSelectedRequested = pyqtSignal()
    clearJobsRequested = pyqtSignal()
    resumeRequested = pyqtSignal()
    stopRequested = pyqtSignal()
    openOutputRequested = pyqtSignal()
    pathsDropped = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 12)
        root.setSpacing(12)

        stats = QHBoxLayout()
        stats.setContentsMargins(0, 0, 0, 0)
        stats.setSpacing(12)
        self.card_total = StatCard("任务总数")
        self.card_running = StatCard("正在压缩")
        self.card_done = StatCard("已完成")
        self.card_saved = StatCard("已节省")
        for card in (self.card_total, self.card_running,
                     self.card_done, self.card_saved):
            stats.addWidget(card, 1)
        root.addLayout(stats)

        self.drop_zone = DropZone()
        self.drop_zone.chooseRequested.connect(self.chooseFolderRequested.emit)
        self.drop_zone.pathsDropped.connect(self.pathsDropped.emit)
        root.addWidget(self.drop_zone)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(8)
        self.btn_remove = QPushButton("移除选中")
        self.btn_remove.setObjectName("ghost")
        self.btn_remove.setCursor(Qt.PointingHandCursor)
        self.btn_remove.setToolTip("移除选中的任务（Delete）")
        self.btn_remove.clicked.connect(self.removeSelectedRequested.emit)
        actions.addWidget(self.btn_remove)

        self.btn_clear = QPushButton("清空列表")
        self.btn_clear.setObjectName("ghost")
        self.btn_clear.setCursor(Qt.PointingHandCursor)
        self.btn_clear.setToolTip("清空未运行的任务列表")
        self.btn_clear.clicked.connect(self.clearJobsRequested.emit)
        actions.addWidget(self.btn_clear)
        actions.addStretch(1)

        self.btn_resume = QPushButton("继续")
        self.btn_resume.setObjectName("pause")
        self.btn_resume.setCursor(Qt.PointingHandCursor)
        self.btn_resume.setToolTip("继续处理已停止/失败/等待的任务")
        self.btn_resume.clicked.connect(self.resumeRequested.emit)
        actions.addWidget(self.btn_resume)

        self.btn_stop = QPushButton("停止")
        self.btn_stop.setObjectName("danger")
        self.btn_stop.setCursor(Qt.PointingHandCursor)
        self.btn_stop.setToolTip("完成当前文件后停止；之后可继续")
        self.btn_stop.clicked.connect(self.stopRequested.emit)
        actions.addWidget(self.btn_stop)

        self.btn_open = QPushButton("打开输出")
        self.btn_open.setObjectName("ghost")
        self.btn_open.setCursor(Qt.PointingHandCursor)
        self.btn_open.setToolTip("打开最近一次输出目录")
        self.btn_open.clicked.connect(self.openOutputRequested.emit)
        actions.addWidget(self.btn_open)
        root.addLayout(actions)

        self.splitter = QSplitter(Qt.Vertical)
        self.splitter.setObjectName("taskSplit")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(8)

        table_card = Card(shadow=False)
        table_layout = QVBoxLayout(table_card)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(0)
        self.table = JobTable(table_card)
        table_layout.addWidget(self.table)
        table_card.setMinimumHeight(140)
        self.splitter.addWidget(table_card)

        self.log = LogView(self.splitter)
        self.log.setMinimumHeight(90)
        self.splitter.addWidget(self.log)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        self.splitter.setSizes([300, 200])
        root.addWidget(self.splitter, 1)

        self.set_action_state(False, False, False, False, False, False, False)

    # ---------------------------------------------------------- public API
    def set_stats(self, total, running, done, saved_gb):
        self.card_total.set_value(str(int(total)))
        self.card_running.set_value(str(int(running)))
        self.card_done.set_value(str(int(done)))
        text = "%.2f GB" % max(0.0, float(saved_gb or 0.0))
        self.card_saved.set_value(text, "success" if saved_gb and saved_gb > 0 else "normal")

    def set_action_state(self, running, stopping, unfinished, has_jobs,
                         has_selection, can_remove, can_open):
        self.btn_remove.setEnabled(bool(has_selection and can_remove))
        self.btn_clear.setEnabled(bool(has_jobs and not running))
        self.btn_resume.setEnabled(bool(unfinished and not running and not stopping))
        self.btn_stop.setEnabled(bool(running and not stopping))
        self.btn_open.setEnabled(bool(can_open))

    def upsert_job(self, job):
        self.table.upsert_job(job)

    def remove_job(self, iid):
        self.table.remove_job(iid)

    def clear_table(self):
        self.table.clear_jobs()

    def selected_iids(self):
        return self.table.selected_iids()

    def set_log_running(self, running):
        self.log.set_running(running)

    def set_log_auto_scroll(self, flag):
        self.log.set_auto_scroll(flag)

    def focus_log_search(self):
        self.log.focus_search()

    def copy_visible_log(self):
        self.log.copy_visible()

    def restore_splitter_sizes(self, sizes):
        if isinstance(sizes, (list, tuple)) and len(sizes) >= 2:
            try:
                self.splitter.setSizes([max(1, int(sizes[0])),
                                        max(1, int(sizes[1]))])
            except Exception:
                pass

    def splitter_sizes(self):
        try:
            return [int(v) for v in self.splitter.sizes()]
        except Exception:
            return []

    def refresh_theme(self):
        for card in self.findChildren(Card):
            card.refresh_theme()
        self.drop_zone.refresh_theme()
        self.log.refresh_theme()


class SettingsPage(QWidget):
    valuesChanged = pyqtSignal()
    themeChanged = pyqtSignal(str)
    samplePathsDropped = pyqtSignal(list)
    clearSamplesRequested = pyqtSignal()

    def __init__(self, settings=None, parent=None):
        super().__init__(parent)
        self._loading = True
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("settingsScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        host = QWidget()
        host.setObjectName("settingsHost")
        host_layout = QHBoxLayout(host)
        host_layout.setContentsMargins(18, 18, 18, 24)
        host_layout.setSpacing(0)
        host_layout.addStretch(1)
        column = QWidget()
        column.setFixedWidth(900)
        column.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        self._column = QVBoxLayout(column)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(14)

        self._build_quality()
        self._build_ads()
        self._build_habits()
        self._build_about()
        self._column.addStretch(1)
        host_layout.addWidget(column, 4)
        host_layout.addStretch(1)
        self.scroll.setWidget(host)
        root.addWidget(self.scroll)

        self.load_settings(settings or {})

    # ---------------------------------------------------------- helpers
    def _card(self, title, hint=None):
        card = Card(shadow=True)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        title_label = QLabel(str(title))
        title_label.setObjectName("cardTitle")
        layout.addWidget(title_label)
        if hint:
            hint_label = QLabel(str(hint))
            hint_label.setObjectName("cardHint")
            hint_label.setWordWrap(True)
            layout.addWidget(hint_label)
        self._column.addWidget(card)
        return card, layout

    def _field(self, grid, row, col, label, spin):
        holder = QWidget()
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        text = QLabel(str(label))
        text.setObjectName("fieldLabel")
        text.setMinimumWidth(88)
        layout.addWidget(text)
        layout.addWidget(spin)
        layout.addStretch(1)
        grid.addWidget(holder, row, col)

    def _emit_changed(self):
        if not self._loading:
            self.valuesChanged.emit()

    # ---------------------------------------------------------- quality
    def _build_quality(self):
        _card, layout = self._card(
            "压缩质量", "预设会覆盖下方数值；手动修改后自动切换为自定义。")
        self.preset = SegmentedControl()
        self.preset.set_items([("high", "高质量"), ("balanced", "平衡"),
                               ("small", "小体积"), ("custom", "自定义")])
        self.preset.currentChanged.connect(self._on_preset)
        layout.addWidget(self.preset)

        grid = QGridLayout()
        grid.setContentsMargins(0, 2, 0, 0)
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(10)
        self.spin_edge = QSpinBox()
        self.spin_edge.setRange(800, 6000)
        self.spin_edge.setSingleStep(100)
        self.spin_edge.setSuffix(" px")
        self.spin_qc = QSpinBox()
        self.spin_qc.setRange(40, 100)
        self.spin_qg = QSpinBox()
        self.spin_qg.setRange(40, 100)
        self.spin_workers = QSpinBox()
        self.spin_workers.setRange(1, 64)
        self._field(grid, 0, 0, "长边上限", self.spin_edge)
        self._field(grid, 0, 1, "彩色质量", self.spin_qc)
        self._field(grid, 1, 0, "灰度质量", self.spin_qg)
        self._field(grid, 1, 1, "并发进程", self.spin_workers)
        layout.addLayout(grid)
        note = QLabel("并发默认 12；机械盘建议 4-8，SSD 可适当提高。")
        note.setObjectName("noteLabel")
        note.setWordWrap(True)
        layout.addWidget(note)
        for spin in (self.spin_edge, self.spin_qc, self.spin_qg,
                     self.spin_workers):
            spin.valueChanged.connect(self._on_quality_edit)

    def _on_quality_edit(self, _value):
        if self._loading:
            return
        self.preset.set_current("custom")
        self._emit_changed()

    def _on_preset(self, key):
        if self._loading or key == "custom":
            return
        values = QUALITY_PRESETS.get(key)
        if not values:
            return
        self._loading = True
        try:
            self.spin_edge.setValue(values[0])
            self.spin_qc.setValue(values[1])
            self.spin_qg.setValue(values[2])
        finally:
            self._loading = False
        self.preset.set_current(key)
        self._emit_changed()

    def _sync_preset(self):
        current = (self.spin_edge.value(), self.spin_qc.value(),
                   self.spin_qg.value())
        matched = "custom"
        for key, values in QUALITY_PRESETS.items():
            if values == current:
                matched = key
                break
        self.preset.set_current(matched)

    # ---------------------------------------------------------- ad detection
    def _build_ads(self):
        _card, layout = self._card(
            "广告页检测", "样图用于跨文件匹配同一广告；阈值越小匹配越严格。")
        self.sample_zone = SampleDropZone()
        self.sample_zone.setToolTip("点击选择图片，或把广告样图直接拖进来")
        self.sample_zone.pathsDropped.connect(self.samplePathsDropped.emit)
        self.sample_zone.clicked.connect(self._pick_samples)
        layout.addWidget(self.sample_zone)

        samples_row = QHBoxLayout()
        samples_row.setContentsMargins(0, 0, 0, 0)
        samples_row.setSpacing(8)
        self.samples_label = QLabel("共 0 张样图")
        self.samples_label.setObjectName("noteLabel")
        self.samples_label.setWordWrap(True)
        samples_row.addWidget(self.samples_label, 1)
        self.btn_clear_samples = QPushButton("清空样图")
        self.btn_clear_samples.setObjectName("ghostSm")
        self.btn_clear_samples.setCursor(Qt.PointingHandCursor)
        self.btn_clear_samples.setEnabled(False)
        self.btn_clear_samples.clicked.connect(self.clearSamplesRequested.emit)
        samples_row.addWidget(self.btn_clear_samples)
        layout.addLayout(samples_row)

        checks = QHBoxLayout()
        checks.setContentsMargins(0, 0, 0, 0)
        checks.setSpacing(18)
        self.cb_qr = QCheckBox("检测二维码（QR）")
        self.cb_qr.setToolTip("使用 OpenCV 在每一页中检测二维码图案")
        self.cb_samples = QCheckBox("使用样图哈希匹配")
        self.cb_samples.setToolTip("用 dHash + pHash 匹配你提供的广告样图")
        self.cb_qr_action = QCheckBox("二维码页也参与自动处理")
        self.cb_qr_action.setToolTip("关闭时二维码页只报告，不移动/删除")
        for box in (self.cb_qr, self.cb_samples, self.cb_qr_action):
            checks.addWidget(box)
            box.toggled.connect(self._emit_changed)
        checks.addStretch(1)
        layout.addLayout(checks)

        mode_row = QHBoxLayout()
        mode_row.setContentsMargins(0, 0, 0, 0)
        mode_row.setSpacing(8)
        mode_label = QLabel("自动处理方式")
        mode_label.setObjectName("fieldLabel")
        mode_row.addWidget(mode_label)
        self.mode_combo = QComboBox()
        for key, text in AD_MODES.items():
            self.mode_combo.addItem(text, key)
        self.mode_combo.currentIndexChanged.connect(self._emit_changed)
        mode_row.addWidget(self.mode_combo)
        mode_row.addStretch(1)
        layout.addLayout(mode_row)

        threshold_row = QHBoxLayout()
        threshold_row.setContentsMargins(0, 0, 0, 0)
        threshold_row.setSpacing(8)
        d_label = QLabel("dHash 阈值")
        d_label.setObjectName("fieldLabel")
        self.spin_dhash = QSpinBox()
        self.spin_dhash.setRange(0, 32)
        p_label = QLabel("pHash 阈值")
        p_label.setObjectName("fieldLabel")
        self.spin_phash = QSpinBox()
        self.spin_phash.setRange(0, 32)
        threshold_row.addWidget(d_label)
        threshold_row.addWidget(self.spin_dhash)
        threshold_row.addSpacing(18)
        threshold_row.addWidget(p_label)
        threshold_row.addWidget(self.spin_phash)
        threshold_row.addStretch(1)
        layout.addLayout(threshold_row)
        self.spin_dhash.valueChanged.connect(self._emit_changed)
        self.spin_phash.valueChanged.connect(self._emit_changed)

        note = QLabel("只报告不会改动文件；隔离/删除前建议先备份。")
        note.setObjectName("noteLabel")
        note.setWordWrap(True)
        layout.addWidget(note)

    def _pick_samples(self):
        paths, _filter = QFileDialog.getOpenFileNames(
            self, "选择广告样图", "",
            "图片 (*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff *.jfif)")
        if paths:
            self.samplePathsDropped.emit(paths)

    def set_samples(self, count, names=None):
        try:
            count = int(count)
        except Exception:
            count = 0
        names = [str(n) for n in (names or []) if str(n)]
        if count:
            shown = "、".join(names[:6])
            if len(names) > 6:
                shown += " …"
            text = "共 %d 张样图" % count
            if shown:
                text += "：" + shown
        else:
            text = "共 0 张样图"
        self.samples_label.setText(text)
        self.btn_clear_samples.setEnabled(count > 0)

    # ---------------------------------------------------------- habits
    def _build_habits(self):
        _card, layout = self._card("使用习惯")
        theme_row = QHBoxLayout()
        theme_row.setContentsMargins(0, 0, 0, 0)
        theme_row.setSpacing(8)
        theme_label = QLabel("界面主题")
        theme_label.setObjectName("fieldLabel")
        theme_row.addWidget(theme_label)
        self.theme_combo = QComboBox()
        self.theme_combo.addItem("跟随系统", "auto")
        self.theme_combo.addItem("浅色", "fluent")
        self.theme_combo.addItem("深色", "devtool")
        self.theme_combo.currentIndexChanged.connect(self._on_theme_combo)
        theme_row.addWidget(self.theme_combo)
        theme_row.addStretch(1)
        layout.addLayout(theme_row)

        self.cb_auto_open = QCheckBox("完成后自动打开输出目录")
        self.cb_auto_open.setToolTip("每个任务成功后打开对应的输出文件夹")
        self.cb_notify = QCheckBox("完成后任务栏提醒")
        self.cb_notify.setToolTip("全部任务结束时闪烁任务栏图标")
        self.cb_log_scroll = QCheckBox("日志自动滚动")
        self.cb_original_name = QCheckBox("完成后用原名（原版保留 _original）")
        self.cb_original_name.setToolTip(
            "勾选：Book 变成压缩版，原版保留为 Book_original；\n"
            "取消：保持旧行为，输出到 Book_compressed，原版不动。\n"
            "处理中途停止/失败时原目录不会被改名。")
        for box in (self.cb_auto_open, self.cb_notify, self.cb_log_scroll,
                    self.cb_original_name):
            layout.addWidget(box)
            box.toggled.connect(self._emit_changed)
        note = QLabel("设置会自动保存。")
        note.setObjectName("noteLabel")
        layout.addWidget(note)

    def _on_theme_combo(self, _index):
        if self._loading:
            return
        pref = self.theme_combo.currentData() or "auto"
        self.themeChanged.emit(pref)
        self._emit_changed()

    # ---------------------------------------------------------- about
    def _build_about(self):
        _card, layout = self._card("关于")
        title = QLabel("MangaCompress v%s" % __version__)
        title.setObjectName("aboutTitle")
        layout.addWidget(title)
        for text in ("Windows 漫画批量压缩工具 · 原文件夹不改动 · 断点续传",
                     "MIT License"):
            label = QLabel(text)
            label.setObjectName("cardHint")
            label.setWordWrap(True)
            layout.addWidget(label)

    # ---------------------------------------------------------- persistence
    def load_settings(self, settings):
        settings = settings or {}
        self._loading = True
        try:
            self.spin_edge.setValue(_int(settings.get("max_edge"), 2000, 800, 6000))
            self.spin_qc.setValue(_int(settings.get("qc"), 82, 40, 100))
            self.spin_qg.setValue(_int(settings.get("qg"), 85, 40, 100))
            self.spin_workers.setValue(_int(settings.get("workers"), 12, 1, 64))
            self.spin_dhash.setValue(_int(settings.get("dhash_thr"), 6, 0, 32))
            self.spin_phash.setValue(_int(settings.get("phash_thr"), 10, 0, 32))
            self.cb_qr.setChecked(_bool(settings.get("use_qr"), True))
            self.cb_samples.setChecked(_bool(settings.get("use_samples"), True))
            self.cb_qr_action.setChecked(_bool(settings.get("qr_action"), True))
            mode = normalize_ad_mode(settings.get("ad_mode", "report"))
            index = self.mode_combo.findData(mode)
            self.mode_combo.setCurrentIndex(index if index >= 0 else 0)
            pref = _theme_pref(settings.get("ui_theme", "auto"))
            tindex = self.theme_combo.findData(pref)
            self.theme_combo.setCurrentIndex(tindex if tindex >= 0 else 0)
            self.cb_auto_open.setChecked(_bool(settings.get("auto_open"), False))
            self.cb_notify.setChecked(_bool(settings.get("notify"), True))
            self.cb_log_scroll.setChecked(_bool(settings.get("log_autoscroll"), True))
            self.cb_original_name.setChecked(
                _bool(settings.get("use_original_name"), True))
            self._sync_preset()
        finally:
            self._loading = False

    def snapshot(self):
        return {
            "max_edge": self.spin_edge.value(),
            "qc": self.spin_qc.value(),
            "qg": self.spin_qg.value(),
            "workers": self.spin_workers.value(),
            "ad_mode": self.mode_combo.currentData() or "report",
            "use_qr": self.cb_qr.isChecked(),
            "use_samples": self.cb_samples.isChecked(),
            "qr_action": self.cb_qr_action.isChecked(),
            "dhash_thr": self.spin_dhash.value(),
            "phash_thr": self.spin_phash.value(),
            "ui_theme": self.theme_combo.currentData() or "auto",
            "auto_open": self.cb_auto_open.isChecked(),
            "notify": self.cb_notify.isChecked(),
            "log_autoscroll": self.cb_log_scroll.isChecked(),
            "use_original_name": self.cb_original_name.isChecked(),
        }

    def set_theme_value(self, pref):
        index = self.theme_combo.findData(_theme_pref(pref))
        if index < 0:
            index = 0
        if index != self.theme_combo.currentIndex():
            self.theme_combo.blockSignals(True)
            self.theme_combo.setCurrentIndex(index)
            self.theme_combo.blockSignals(False)

    def theme_value(self):
        return self.theme_combo.currentData() or "auto"

    def refresh_theme(self):
        for card in self.findChildren(Card):
            card.refresh_theme()
        self.sample_zone.refresh_theme()

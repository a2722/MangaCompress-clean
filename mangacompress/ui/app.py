# -*- coding: utf-8 -*-
"""Application controller: settings/samples, job queue, subprocess and UI glue."""
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time

from PyQt5.QtCore import QAbstractNativeEventFilter, QTimer
from PyQt5.QtWidgets import QApplication, QFileDialog, QMessageBox

from .. import config
from ..hashing import compute_hashes, load_samples, save_samples
from ..jobrunner import JobRunner
from ..utils import human_eta, human_gb, wpath
from . import theme, widgets
from .window import MainWindow

APP_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLI_ENTRY = os.path.join(APP_DIR, "run_cli.py")
IMG_EXT = config.IMG_EXT
IDLE_TEXT = "就绪 · 拖入文件夹自动开始"


def _fmt_elapsed(seconds):
    try:
        seconds = max(0, int(seconds))
    except Exception:
        seconds = 0
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return "%d:%02d:%02d" % (hours, minutes, secs)
    return "%02d:%02d" % (minutes, secs)


def _bool(value, default=False):
    if isinstance(value, bool):
        return value
    if value is None:
        return bool(default)
    if isinstance(value, str):
        return value.strip().lower() not in ("0", "false", "no", "off", "")
    return bool(value)


def _classify_log(text):
    raw = str(text)
    low = raw.lower()
    if "traceback" in low or "fail " in low or "错误" in raw:
        return "error"
    if ("stop requested" in low or "已请求停止" in raw
            or "中断" in raw or "警告" in raw or "已停止" in raw):
        return "warning"
    if (raw.startswith("done=") or "全部完成" in raw or "已加入" in raw
            or "完成：" in raw or "自动开始" in raw):
        return "success"
    return "info"


def _unique_sidecar(path, suffix):
    """Return a non-existing sibling path: <path><suffix>, then _2, _3, ..."""
    base = path.rstrip("\\/")
    candidate = base + suffix
    if not os.path.exists(wpath(candidate)):
        return candidate
    index = 2
    while True:
        candidate = "%s%s_%d" % (base, suffix, index)
        if not os.path.exists(wpath(candidate)):
            return candidate
        index += 1


def _rename_with_retry(src, dst, attempts=4):
    """Rename a directory, retrying briefly for Explorer/AV transient locks."""
    last = None
    for attempt in range(attempts):
        try:
            os.rename(wpath(src), wpath(dst))
            return
        except OSError as exc:
            last = exc
            time.sleep(0.25 * (attempt + 1))
    if last is not None:
        raise last


def _adopt_original_name(src, out):
    """Swap a completed output folder into the original folder name.

    Final layout: ``Book`` (compressed) + ``Book_original`` (untouched original).
    The temporary ``Book_compressed`` folder only exists during processing, so a
    stop/failure never leaves the original renamed or the source missing.
    Returns ``(backup_path, moved_quarantine_or_None)``.
    """
    src = os.path.abspath(src)
    out = os.path.abspath(out)
    if os.path.normcase(src) == os.path.normcase(out):
        return None, None
    if not os.path.isdir(wpath(src)):
        raise RuntimeError("原文件夹不存在")
    if not os.path.isdir(wpath(out)):
        raise RuntimeError("输出文件夹不存在")

    backup = _unique_sidecar(src, config.ORIGINAL_SUFFIX)
    quarantine_old = out.rstrip("\\/") + "_ads_quarantine"
    quarantine_new = None

    _rename_with_retry(src, backup)
    try:
        _rename_with_retry(out, src)
    except Exception as exc:
        # Put the original back so the user never loses the source name.
        try:
            _rename_with_retry(backup, src)
        except Exception as rollback_exc:
            raise RuntimeError(
                "改用原名失败且回滚失败；原版在 %s，输出在 %s；%s / %s"
                % (backup, out, exc, rollback_exc))
        raise

    if os.path.isdir(wpath(quarantine_old)):
        try:
            quarantine_new = _unique_sidecar(src, "_ads_quarantine")
            _rename_with_retry(quarantine_old, quarantine_new)
        except Exception:
            quarantine_new = None
    return backup, quarantine_new


def _prepare_high_dpi():
    """Enable Qt high-DPI scaling before QApplication is constructed."""
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    try:
        from PyQt5.QtCore import Qt
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
        QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    except Exception:
        pass
    try:
        from PyQt5.QtGui import QGuiApplication
        policy = getattr(Qt, "HighDpiScaleFactorRoundingPolicy", None)
        setter = getattr(QGuiApplication,
                         "setHighDpiScaleFactorRoundingPolicy", None)
        if policy is not None and setter is not None:
            setter(policy.PassThrough)
    except Exception:
        pass


class _ThemeEventFilter(QAbstractNativeEventFilter):
    """Listen for WM_SETTINGCHANGE and re-check the OS theme when needed."""

    def __init__(self, app):
        super().__init__()
        self.app = app

    def nativeEventFilter(self, event_type, message):
        try:
            raw = event_type.data() if hasattr(event_type, "data") else event_type
            if raw in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
                import ctypes
                import ctypes.wintypes
                msg = ctypes.wintypes.MSG.from_address(int(message))
                if msg.message == 0x001A:  # WM_SETTINGCHANGE
                    self.app._schedule_system_theme_check()
        except Exception:
            pass
        return False, 0


class App:
    def __init__(self, qapp=None):
        if qapp is None:
            if QApplication.instance() is None:
                _prepare_high_dpi()
            qapp = QApplication.instance() or QApplication(sys.argv)
        self.qapp = qapp
        try:
            self.qapp.setApplicationName("MangaCompress")
            self.qapp.setOrganizationName("MangaCompress")
            self.qapp.setWindowIcon(widgets.app_icon())
        except Exception:
            pass

        self.settings = self._load_settings()
        self.samples = load_samples(config.DEFAULT_SAMPLES)
        self.jobs = {}
        self.job_seq = 0
        self.msgq = queue.Queue()
        self.lock = threading.RLock()
        self.running = False
        self.stopping = False
        self.paused = False
        self.closing = False
        self.last_out = None
        self.runner = None

        theme_name = theme.resolve_theme(self.settings.get("ui_theme", "auto"))
        theme.apply_theme(self.qapp, theme_name)
        self.window = MainWindow(self.settings, self._on_close)
        self._connect()
        self.window.refresh_theme(theme_name)
        self.window.set_theme_pref(self.settings.get("ui_theme", "auto"))
        self.window.task_page.set_log_auto_scroll(
            _bool(self.settings.get("log_autoscroll"), True))
        self._refresh_samples_ui()
        self._update_stats_and_nav()
        self._update_buttons()
        self.window.set_status(IDLE_TEXT, "muted")
        self.window.set_progress(0)
        self.window.set_right("")

        self._poll_timer = QTimer(self.window)
        self._poll_timer.setInterval(100)
        self._poll_timer.timeout.connect(self._poll_queue)
        self._poll_timer.start()
        self._elapsed_timer = QTimer(self.window)
        self._elapsed_timer.setInterval(1000)
        self._elapsed_timer.timeout.connect(self._tick_elapsed)
        self._elapsed_timer.start()
        self._save_timer = QTimer(self.window)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(300)
        self._save_timer.timeout.connect(self._save_settings)
        self._theme_timer = QTimer(self.window)
        self._theme_timer.setInterval(3000)
        self._theme_timer.timeout.connect(self._check_system_theme)
        self._theme_timer.start()
        self._theme_check_pending = False
        self._native_filter = None
        if os.name == "nt":
            try:
                self._native_filter = _ThemeEventFilter(self)
                self.qapp.installNativeEventFilter(self._native_filter)
            except Exception:
                self._native_filter = None
        self.log(IDLE_TEXT, "info")

    # ---------------------------------------------------------- wiring
    def _connect(self):
        page = self.window.task_page
        page.chooseFolderRequested.connect(self.choose_folder)
        page.removeSelectedRequested.connect(self.remove_selected)
        page.clearJobsRequested.connect(self.clear_jobs)
        page.resumeRequested.connect(self.resume)
        page.stopRequested.connect(self.stop)
        page.openOutputRequested.connect(lambda: self.open_output())
        page.pathsDropped.connect(self.handle_drop)
        page.table.openOutputRequested.connect(self.open_output)
        page.table.actionRequested.connect(self._on_job_action)
        page.table.selectionUpdated.connect(lambda *_args: self._update_buttons())
        page.log.statusMessage.connect(self.toast)

        settings = self.window.settings_page
        settings.valuesChanged.connect(self._on_settings_changed)
        settings.themeChanged.connect(self.set_theme)
        settings.samplePathsDropped.connect(self.add_samples)
        settings.clearSamplesRequested.connect(self.clear_samples)

        self.window.addFolderRequested.connect(self.choose_folder)
        self.window.openOutputRequested.connect(lambda: self.open_output())
        self.window.themeSelected.connect(self.set_theme)
        self.window.pathsDropped.connect(self.handle_drop)

    # ---------------------------------------------------------- settings
    def _load_settings(self):
        try:
            with open(config.SETTINGS_FILE, encoding="utf-8") as handle:
                data = json.load(handle)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _setting(self, key, default=None):
        try:
            return self.window.settings_page.snapshot().get(key, default)
        except Exception:
            return self.settings.get(key, default)

    def _save_settings(self):
        if not getattr(self, "window", None):
            return
        try:
            snapshot = self.window.settings_page.snapshot()
        except Exception:
            snapshot = {}
        data = dict(self.settings)
        data.update(snapshot)
        data["window_geometry"] = self.window.geometry_b64()
        data["splitter_sizes"] = self.window.splitter_sizes()
        directory = os.path.dirname(config.SETTINGS_FILE)
        temp = None
        try:
            os.makedirs(directory, exist_ok=True)
            fd, temp = tempfile.mkstemp(prefix="settings-", suffix=".tmp",
                                        dir=directory)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=1)
            os.replace(temp, config.SETTINGS_FILE)
            temp = None
        except Exception:
            if temp:
                try:
                    os.remove(temp)
                except OSError:
                    pass
            return
        self.settings = data

    def _on_settings_changed(self):
        try:
            auto_scroll = _bool(self._setting("log_autoscroll", True), True)
            self.window.task_page.set_log_auto_scroll(auto_scroll)
        except Exception:
            pass
        self._save_timer.start()

    def _check_system_theme(self):
        try:
            if self.window.settings_page.theme_value() != "auto":
                return
            if theme.detect_system_theme() != theme.current_theme():
                self.set_theme("auto")
        except Exception:
            pass

    def _schedule_system_theme_check(self):
        if getattr(self, "_theme_check_pending", False):
            return
        self._theme_check_pending = True

        def run():
            self._theme_check_pending = False
            self._check_system_theme()

        QTimer.singleShot(250, run)

    def set_theme(self, pref):
        pref = str(pref or "auto")
        if pref not in ("auto", "fluent", "devtool"):
            pref = "auto"
        self.settings["ui_theme"] = pref
        name = theme.apply_theme(self.qapp, theme.resolve_theme(pref))
        self.window.settings_page.set_theme_value(pref)
        self.window.set_theme_pref(pref)
        self.window.refresh_theme(name)
        self._save_settings()
        label = {"auto": "跟随系统", "fluent": "浅色", "devtool": "深色"}[pref]
        self.log("界面主题：%s" % label, "info")

    def current_theme(self):
        return theme.current_theme()

    # ---------------------------------------------------------- logging
    def log(self, text, level="info"):
        try:
            self.window.task_page.log.append(text, level)
        except Exception:
            pass

    def toast(self, text):
        widgets.show_toast(self.window, text)

    # ---------------------------------------------------------- drops / jobs
    def handle_drop(self, paths):
        folders, images = [], []
        for raw in paths or []:
            path = str(raw).strip().strip('{}"')
            if not path:
                continue
            if os.path.isdir(path):
                folders.append(path)
            elif os.path.splitext(path)[1].lower() in IMG_EXT:
                images.append(path)
        for folder in folders:
            self.add_job(folder)
        if images:
            self.add_samples(images)
        if not folders and not images:
            self.toast("没有可处理的文件夹或图片")

    def choose_folder(self):
        directory = QFileDialog.getExistingDirectory(
            self.window, "选择漫画文件夹", "")
        if directory:
            self.add_job(directory)

    def add_job(self, path):
        if not path:
            return
        src = os.path.abspath(path)
        if not os.path.isdir(src):
            self.toast("请拖入文件夹")
            return
        new_job = None
        duplicate = None
        done_with_backup = False
        with self.lock:
            for job in self.jobs.values():
                if os.path.normcase(job["src"]) == os.path.normcase(src):
                    duplicate = job
                    break
            if duplicate is not None:
                if (duplicate.get("status") == "完成"
                        and duplicate.get("backup")):
                    done_with_backup = True
                elif duplicate.get("status") == "压缩中":
                    pass
                else:
                    duplicate["status"] = "等待"
                    duplicate["progress"] = 0
                    duplicate["elapsed_text"] = "—"
                    duplicate["start_ts"] = None
            else:
                self.job_seq += 1
                iid = "job%d" % self.job_seq
                out = src.rstrip("\\/") + config.SUFFIX
                new_job = {
                    "iid": iid, "src": src, "out": out, "status": "等待",
                    "size": "计算中…", "progress": 0, "elapsed_text": "—",
                    "start_ts": None, "in_gb": 0.0, "out_gb": 0.0, "fail": 0,
                }
                self.jobs[iid] = new_job

        if duplicate is not None:
            if done_with_backup:
                self.toast("该目录已是压缩结果；原版在 %s"
                           % os.path.basename(
                               duplicate.get("backup") or "备份目录"))
                return
            if duplicate.get("status") == "压缩中":
                self.toast("该文件夹正在压缩")
                return
            self.paused = False
            self.window.task_page.upsert_job(duplicate)
            self.log("重新加入队列：%s" % src, "info")
            self.toast("已重新加入队列")
            QTimer.singleShot(60, self._kick)
        else:
            self.window.task_page.upsert_job(new_job)
            self.log("加入队列：%s" % src, "info")
            self.toast("已加入队列：%s" % os.path.basename(src))
            threading.Thread(target=self._measure_job,
                             args=(new_job["iid"], src), daemon=True).start()
            self.paused = False
            QTimer.singleShot(60, self._kick)
        self._update_stats_and_nav()
        self._update_buttons()

    def _measure_job(self, iid, src):
        total = 0
        try:
            for root, _dirs, files in os.walk(src):
                for name in files:
                    try:
                        total += os.path.getsize(os.path.join(root, name))
                    except OSError:
                        pass
        except Exception:
            pass
        self.msgq.put(("size", iid, total))

    def _read_opts(self):
        snapshot = self.window.settings_page.snapshot()
        try:
            return {
                "edge": max(400, min(6000, int(snapshot["max_edge"]))),
                "qc": max(40, min(100, int(snapshot["qc"]))),
                "qg": max(40, min(100, int(snapshot["qg"]))),
                "workers": max(1, min(64, int(snapshot["workers"]))),
                "mode": snapshot.get("ad_mode", "report"),
                "use_qr": bool(snapshot.get("use_qr")),
                "use_samples": bool(snapshot.get("use_samples")),
                "qr_action": bool(snapshot.get("qr_action")),
                "dthr": max(0, min(32, int(snapshot.get("dhash_thr", 6)))),
                "pthr": max(0, min(32, int(snapshot.get("phash_thr", 10)))),
            }
        except Exception:
            self.toast("参数不正确，请检查设置")
            return None

    # ---------------------------------------------------------- queue
    def _kick(self):
        opts = self._read_opts()
        if not opts:
            self._update_buttons()
            return
        with self.lock:
            if self.running:
                return
            pending = [j for j in self.jobs.values()
                       if j.get("status") in ("等待", "已停止", "失败")]
            if not pending:
                self._update_buttons()
                return
            for job in pending:
                job["status"] = "等待"
                job["progress"] = 0
                job["elapsed_text"] = "—"
                job["start_ts"] = None
            self.running = True
            self.stopping = False
            self.paused = False
        for job in pending:
            self.window.task_page.upsert_job(job)
        self._save_settings()
        self.log("自动开始：%d 个任务" % len(pending), "info")
        self.window.task_page.set_log_running(True)
        self.window.set_status("正在准备压缩…", "running")
        self.window.set_progress(0)
        self.window.set_right("")
        self._update_stats_and_nav()
        self._update_buttons()
        threading.Thread(target=self._queue_loop, args=(opts,),
                         daemon=True).start()

    def _queue_loop(self, opts):
        try:
            while True:
                with self.lock:
                    if self.stopping:
                        break
                    job = next((j for j in self.jobs.values()
                                if j.get("status") == "等待"), None)
                    if job is None:
                        break
                    job["status"] = "压缩中"
                    job["start_ts"] = time.time()
                    job["progress"] = 0
                    job["elapsed_text"] = "00:00"
                self.msgq.put(("job_status", job["iid"], "压缩中"))
                self._run_one(job, opts)
        finally:
            self.msgq.put(("run_state", None, None))

    def _run_one(self, job, opts):
        iid = job["iid"]
        stop_file = os.path.join(config.DEFAULT_STATE_DIR, "stop_gui.txt")
        try:
            os.makedirs(config.DEFAULT_STATE_DIR, exist_ok=True)
        except Exception:
            pass
        cmd = [sys.executable, CLI_ENTRY,
               "--src", job["src"], "--out", job["out"],
               "--workers", str(opts["workers"]),
               "--max-edge", str(opts["edge"]),
               "--qc", str(opts["qc"]), "--qg", str(opts["qg"]),
               "--ad-mode", opts["mode"],
               "--samples", config.DEFAULT_SAMPLES,
               "--stop-file", stop_file,
               "--dhash-thr", str(opts["dthr"]),
               "--phash-thr", str(opts["pthr"]),
               "--state-dir", config.DEFAULT_STATE_DIR]
        if not opts["use_qr"]:
            cmd.append("--no-qr")
        if not opts["use_samples"]:
            cmd.append("--no-samples")
        if not opts["qr_action"]:
            cmd.append("--no-qr-action")

        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONPATH"] = APP_DIR + os.pathsep + env.get("PYTHONPATH", "")
        runner = JobRunner(env)
        self.runner = runner
        try:
            rc = runner.start(
                cmd, APP_DIR, stop_file,
                lambda data: self.msgq.put(("progress", iid, data)),
                lambda message: self.msgq.put(("log", message, None)),
                lambda data: self.msgq.put(("done", iid, data)))
        except Exception as exc:
            self.msgq.put(("log", "启动压缩进程失败：%s" % exc, "error"))
            rc = -1
        finally:
            self.runner = None

        old_out = job["out"]
        if (rc == 0 and not self.stopping
                and _bool(self._setting("use_original_name", True), True)):
            try:
                backup, moved_quarantine = _adopt_original_name(
                    job["src"], old_out)
                if backup:
                    with self.lock:
                        job["backup"] = backup
                        job["out"] = job["src"]
                        job["swap_done"] = True
                        if opts["mode"] != "none":
                            # Derive from the known report name instead of racing
                            # the queued DONE message from the subprocess.
                            job["report"] = os.path.join(
                                job["src"], "_ads_report.csv")
                    self.msgq.put((
                        "log",
                        "已改用原名：%s（原版备份：%s）"
                        % (job["src"], backup), "success"))
                quarantine_old = old_out.rstrip("\\/") + "_ads_quarantine"
                if os.path.isdir(wpath(quarantine_old)):
                    if moved_quarantine:
                        self.msgq.put((
                            "log",
                            "广告隔离目录已改名：%s" % moved_quarantine,
                            "info"))
                    else:
                        self.msgq.put((
                            "log",
                            "提示：广告隔离目录未能改名，仍在 %s"
                            % quarantine_old, "warning"))
            except Exception as exc:
                with self.lock:
                    job["swap_error"] = str(exc)
                self.msgq.put((
                    "log",
                    "压缩完成，但改用原名失败：%s（原目录未动，输出仍在 %s）"
                    % (exc, old_out), "error"))

        with self.lock:
            status = "已停止" if self.stopping else ("完成" if rc == 0 else "失败")
            job["status"] = status
            if job.get("start_ts"):
                job["elapsed_text"] = _fmt_elapsed(time.time() - job["start_ts"])
        self.msgq.put(("job_status", iid, status))

    def stop(self):
        with self.lock:
            if not self.running:
                return
            self.stopping = True
            self.paused = True
        if self.runner is not None:
            try:
                self.runner.request_stop()
            except Exception:
                pass
        self.log("已请求停止：当前文件处理完后退出；可点「继续」或重新拖入文件夹恢复。",
                 "warning")
        self.window.set_status("正在停止 · 等待当前文件完成", "warn")
        self.window.set_right("")
        self._update_buttons()

    def resume(self):
        with self.lock:
            if self.running:
                return
            self.paused = False
            self.stopping = False
        self._kick()

    def retry(self, iid):
        with self.lock:
            job = self.jobs.get(str(iid))
            if job is None:
                return
            if job.get("status") == "压缩中":
                return
            job["status"] = "等待"
            job["progress"] = 0
            job["elapsed_text"] = "—"
            job["start_ts"] = None
            self.paused = False
        self.window.task_page.upsert_job(job)
        self.log("重试：%s" % job["src"], "info")
        self.toast("已重新加入队列")
        self._update_stats_and_nav()
        self._update_buttons()
        QTimer.singleShot(60, self._kick)

    def remove_selected(self, iids=None):
        if iids is None:
            iids = self.window.task_page.selected_iids()
        if not iids:
            return
        removed, skipped = [], 0
        with self.lock:
            for iid in list(iids):
                job = self.jobs.get(str(iid))
                if job is None:
                    continue
                if job.get("status") == "压缩中":
                    skipped += 1
                    continue
                del self.jobs[str(iid)]
                removed.append(str(iid))
        for iid in removed:
            self.window.task_page.remove_job(iid)
        if skipped:
            self.toast("正在压缩的任务不能移除")
        if removed:
            self.log("已移除 %d 个任务" % len(removed), "info")
        if not self.running and not self.jobs:
            self.window.set_status(IDLE_TEXT, "muted")
            self.window.set_progress(0)
            self.window.set_right("")
        self._update_stats_and_nav()
        self._update_buttons()

    def clear_jobs(self):
        with self.lock:
            if self.running:
                running = True
            else:
                running = False
                self.jobs.clear()
        if running:
            self.toast("运行中不能清空列表")
            return
        self.window.task_page.clear_table()
        self.window.set_status(IDLE_TEXT, "muted")
        self.window.set_progress(0)
        self.window.set_right("")
        self.log("已清空任务列表", "info")
        self.toast("已清空任务列表")
        self._update_stats_and_nav()
        self._update_buttons()

    # ---------------------------------------------------------- output
    def open_output(self, iid=None):
        target = None
        with self.lock:
            job = self.jobs.get(str(iid)) if iid else None
            if job is not None:
                target = job.get("out")
            if not target:
                if self.last_out and os.path.isdir(self.last_out):
                    target = self.last_out
                else:
                    target = next((j.get("out") for j in self.jobs.values()
                                   if j.get("status") == "完成"), None)
            if not target:
                selected = self.window.task_page.selected_iids()
                if selected:
                    target = self.jobs.get(selected[0], {}).get("out")
        if target and os.path.isdir(target):
            try:
                os.startfile(target)
            except Exception:
                self.toast("打开输出目录失败")
        else:
            self.toast("还没有生成输出目录")

    def reveal_output(self, iid=None):
        target = None
        with self.lock:
            job = self.jobs.get(str(iid)) if iid else None
            if job is not None:
                target = job.get("out")
            if not target:
                target = self.last_out
        if not target or not os.path.isdir(target):
            self.toast("还没有生成输出目录")
            return
        try:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(target)])
        except Exception:
            self.open_output(iid)

    def copy_path(self, iid=None):
        with self.lock:
            job = self.jobs.get(str(iid)) if iid else None
            text = (job or {}).get("out") or (job or {}).get("src") or ""
        if not text:
            selected = self.window.task_page.selected_iids()
            if selected:
                with self.lock:
                    job = self.jobs.get(selected[0], {})
                    text = job.get("out") or job.get("src") or ""
        if text:
            QApplication.clipboard().setText(text)
            self.toast("已复制路径")

    def _on_job_action(self, iid, action):
        if action == "open":
            self.open_output(iid)
        elif action == "reveal":
            self.reveal_output(iid)
        elif action == "retry":
            self.retry(iid)
        elif action == "remove":
            self.remove_selected([iid])
        elif action == "copy":
            self.copy_path(iid)

    # ---------------------------------------------------------- samples
    def add_samples(self, paths):
        images = [p for p in (paths or [])
                  if os.path.splitext(str(p))[1].lower() in IMG_EXT]
        if not images:
            self.toast("没有可用的图片")
            return
        self.log("计算样图哈希：%d 张 …" % len(images), "info")

        def work():
            new_samples, errors = [], []
            for path in images:
                try:
                    dhash, phash = compute_hashes(path)
                    new_samples.append({"name": os.path.basename(path),
                                        "dhash": dhash, "phash": phash})
                except Exception as exc:
                    errors.append((path, exc))
            for path, exc in errors:
                self.msgq.put(("log", "样图失败 %s: %s"
                               % (os.path.basename(path), exc), "error"))
            self.msgq.put(("samples_added", new_samples, None))

        threading.Thread(target=work, daemon=True).start()

    def _handle_samples_added(self, new_samples):
        if not new_samples:
            self.toast("没有成功加入样图")
            return
        self.samples.extend(new_samples)
        try:
            save_samples(config.DEFAULT_SAMPLES, self.samples)
        except Exception as exc:
            self.log("保存样图失败：%s" % exc, "error")
        self._refresh_samples_ui()
        self.log("已加入 %d 张广告样图（共 %d 张）"
                 % (len(new_samples), len(self.samples)), "success")
        self.toast("已加入 %d 张广告样图" % len(new_samples))

    def clear_samples(self):
        self.samples = []
        try:
            save_samples(config.DEFAULT_SAMPLES, self.samples)
        except Exception:
            pass
        self._refresh_samples_ui()
        self.log("已清空广告样图", "info")
        self.toast("已清空广告样图")

    def _refresh_samples_ui(self):
        names = [s.get("name", "") for s in self.samples]
        self.window.settings_page.set_samples(len(self.samples), names)

    # ---------------------------------------------------------- message pump
    def _poll_queue(self):
        try:
            while True:
                kind, a, b = self.msgq.get_nowait()
                if kind == "log":
                    self.log(a, b or _classify_log(a))
                elif kind == "progress":
                    self._handle_progress(a, b)
                elif kind == "job_status":
                    self._handle_job_status(a, b)
                elif kind == "done":
                    self._handle_done(a, b)
                elif kind == "size":
                    self._handle_size(a, b)
                elif kind == "samples_added":
                    self._handle_samples_added(a)
                elif kind == "run_state":
                    self._handle_run_state()
        except queue.Empty:
            pass

    def _handle_size(self, iid, total):
        with self.lock:
            job = self.jobs.get(str(iid))
        if job is None:
            return
        job["size"] = human_gb(total) if total else "0.00 GB"
        self.window.task_page.upsert_job(job)

    def _handle_done(self, iid, data):
        with self.lock:
            job = self.jobs.get(str(iid))
        if job is None:
            return
        # The worker may have already swapped the folder to its original name;
        # in that case do not overwrite the final path with the temp one.
        if not job.get("swap_done"):
            job["out"] = data.get("out") or job.get("out")
            job["report"] = data.get("report", "")
        job["ad_candidates"] = data.get("ad_candidates", 0)
        job["ad_acted"] = data.get("ad_acted", 0)
        job["fail"] = data.get("fail", job.get("fail", 0))
        self.last_out = job["out"]

    def _handle_progress(self, iid, data):
        with self.lock:
            job = self.jobs.get(str(iid))
        if job is None:
            return
        total = data.get("total") or 0
        done = data.get("done", 0)
        try:
            fraction = (done / float(total)) if total else 0.0
        except Exception:
            fraction = 0.0
        finished = bool(data.get("finished"))
        # "finished" means the CLI run ended, not that every page was done:
        # a stop request makes the engine emit its final progress with
        # done < total. Keep the partial fraction so the bar cannot jump to 100%.
        if total:
            progress = max(0.0, min(100.0, fraction * 100.0))
        else:
            progress = 100.0 if finished else 0.0
        job["progress"] = progress
        job["done"] = done
        job["total"] = total
        job["fail"] = data.get("fail", job.get("fail", 0))
        if finished:
            job["in_gb"] = float(data.get("total_gb")
                                 or job.get("in_gb") or 0.0)
            job["out_gb"] = float(data.get("out_gb") or 0.0)
        else:
            job["out_gb"] = float(data.get("out_gb")
                                  or job.get("out_gb") or 0.0)
        if job.get("start_ts"):
            job["elapsed_text"] = _fmt_elapsed(time.time() - job["start_ts"])
        self.window.task_page.upsert_job(job)
        self._update_stats_and_nav()
        if not finished:
            self.window.set_status(
                "正在压缩 · %s" % os.path.basename(job.get("src", "")),
                "running")
            self.window.set_right("%s MB/s · ETA %s"
                                  % (data.get("mbps", 0),
                                     human_eta(data.get("eta_sec"))))
            self.window.set_progress(self._overall_fraction())
        elif total and done < total:
            self.window.set_status(
                "已停止 · 已处理 %d/%d 页，点「继续」可恢复" % (done, total),
                "warn")
            self.window.set_right("")
            self.window.set_progress(self._overall_fraction())
        else:
            self.window.set_status(
                "完成：%s · 失败 %d"
                % (os.path.basename(job.get("out", "")),
                   int(job.get("fail") or 0)), "success")
            self.window.set_right("")
            self.window.set_progress(self._overall_fraction())

    def _handle_job_status(self, iid, status):
        with self.lock:
            job = self.jobs.get(str(iid))
        if job is None:
            return
        job["status"] = status
        if status == "压缩中":
            if not job.get("start_ts"):
                job["start_ts"] = time.time()
            self.window.task_page.set_log_running(True)
            self.window.set_status(
                "正在压缩 · %s" % os.path.basename(job.get("src", "")),
                "running")
        elif status == "完成":
            job["progress"] = 100.0
            saved = max(0.0, float(job.get("in_gb") or 0)
                        - float(job.get("out_gb") or 0))
            self.last_out = job.get("out") or self.last_out
            if job.get("swap_error"):
                self.log("压缩完成，但改名失败：%s；原目录未动，输出仍在 %s"
                         % (job["swap_error"], job.get("out", "")), "warning")
                self.toast("完成，但改名失败；输出在 %s"
                           % os.path.basename(job.get("out", "")))
            elif job.get("backup"):
                self.log("完成：%s（原名）｜原版备份：%s｜失败 %d"
                         % (job.get("src", ""), job["backup"],
                            int(job.get("fail") or 0)), "success")
                self.toast("已完成 %s · 原版备份 %s · 节省 %.2f GB"
                           % (os.path.basename(job.get("src", "")),
                              os.path.basename(job["backup"]), saved))
            else:
                self.log("完成：%s → %s（失败 %d）"
                         % (job.get("src", ""), job.get("out", ""),
                            int(job.get("fail") or 0)), "success")
                self.toast("已完成 %s · 节省 %.2f GB"
                           % (os.path.basename(job.get("src", "")), saved))
            if job.get("report"):
                self.log("广告报告：%s（候选 %d，处理 %d）"
                         % (job["report"], job.get("ad_candidates", 0),
                            job.get("ad_acted", 0)), "info")
            if _bool(self._setting("auto_open", False), False):
                self.open_output(job["iid"])
        elif status == "失败":
            self.log("失败：%s" % job.get("src", ""), "error")
            self.toast("失败：%s" % os.path.basename(job.get("src", "")))
            self.window.set_status(
                "任务失败 · %s" % os.path.basename(job.get("src", "")),
                "danger")
        elif status == "已停止":
            self.log("已停止：%s" % job.get("src", ""), "warning")
            self.toast("已停止：%s" % os.path.basename(job.get("src", "")))
        self.window.task_page.upsert_job(job)
        self._update_stats_and_nav()
        self._update_buttons()

    def _handle_run_state(self):
        with self.lock:
            self.running = False
            self.stopping = False
            jobs = list(self.jobs.values())
            waiting = any(j.get("status") == "等待" for j in jobs)
        self.window.task_page.set_log_running(False)
        self._update_stats_and_nav()
        self._update_buttons()
        unfinished = any(j.get("status") in ("等待", "已停止", "失败")
                         for j in jobs)
        failed = any(j.get("status") in ("失败", "已停止") for j in jobs)
        saved = sum(max(0.0, float(j.get("in_gb") or 0)
                        - float(j.get("out_gb") or 0)) for j in jobs)
        if self.paused:
            self.window.set_status("已停止 · 点「继续」或重新拖入可恢复", "warn")
            self.window.set_right("")
            self.window.set_progress(self._overall_fraction(0.0))
        elif failed:
            self.window.set_status("有任务中止/失败 · 点「继续」可重试", "warn")
            self.window.set_right("")
            self.window.set_progress(self._overall_fraction(0.0))
        elif jobs and not unfinished:
            self.window.set_status("全部完成 · 已节省 %.2f GB" % saved, "success")
            self.window.set_right("")
            self.window.set_progress(100)
            self.toast("全部完成 · 已节省 %.2f GB" % saved)
            if _bool(self._setting("notify", True), True):
                try:
                    QApplication.alert(self.window, 5000)
                except Exception:
                    pass
        else:
            self.window.set_status(IDLE_TEXT, "muted")
            self.window.set_right("")
            self.window.set_progress(self._overall_fraction(0.0))
        if waiting and not self.paused:
            QTimer.singleShot(60, self._kick)

    def _overall_fraction(self, _current_fraction=None):
        """Overall progress across jobs, using partial progress for stopped jobs.

        A stopped job must not be counted as 100% done just because it has a
        terminal status; otherwise the bar jumps to full while pages remain.
        """
        with self.lock:
            jobs = list(self.jobs.values())
        if not jobs:
            return 0.0
        total_fraction = 0.0
        for job in jobs:
            status = job.get("status")
            if status == "完成":
                fraction = 1.0
            elif status in ("压缩中", "已停止", "失败"):
                try:
                    fraction = float(job.get("progress") or 0) / 100.0
                except Exception:
                    fraction = 0.0
            else:
                fraction = 0.0
            total_fraction += max(0.0, min(1.0, fraction))
        return max(0.0, min(100.0, total_fraction / len(jobs) * 100.0))

    def _tick_elapsed(self):
        now = time.time()
        updates = []
        with self.lock:
            for job in self.jobs.values():
                if job.get("status") == "压缩中" and job.get("start_ts"):
                    text = _fmt_elapsed(now - job["start_ts"])
                    job["elapsed_text"] = text
                    updates.append((job["iid"], text))
        for iid, text in updates:
            try:
                self.window.task_page.table.update_elapsed(iid, text)
            except Exception:
                pass

    def _update_stats_and_nav(self):
        with self.lock:
            jobs = list(self.jobs.values())
        total = len(jobs)
        running = sum(1 for j in jobs if j.get("status") == "压缩中")
        done = sum(1 for j in jobs if j.get("status") == "完成")
        saved = sum(max(0.0, float(j.get("in_gb") or 0)
                        - float(j.get("out_gb") or 0)) for j in jobs)
        self.window.task_page.set_stats(total, running, done, saved)
        self.window.set_nav_badge(total)

    def _update_buttons(self):
        with self.lock:
            jobs = {iid: dict(job) for iid, job in self.jobs.items()}
        unfinished = any(j.get("status") in ("等待", "已停止", "失败")
                         for j in jobs.values())
        selected = self.window.task_page.selected_iids()
        can_remove = any(jobs.get(iid, {}).get("status") != "压缩中"
                         for iid in selected)
        can_open = bool(self.last_out and os.path.isdir(self.last_out)) or any(
            j.get("status") == "完成" for j in jobs.values())
        self.window.task_page.set_action_state(
            self.running, self.stopping, unfinished, bool(jobs),
            bool(selected), can_remove, can_open)

    # ---------------------------------------------------------- close
    def _on_close(self, window, event):
        if self.closing:
            event.accept()
            return
        if self.running:
            reply = QMessageBox.question(
                window, "退出 MangaCompress",
                "正在压缩，确定要退出吗？\n（下次拖入同一文件夹可续传）",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if reply != QMessageBox.Yes:
                event.ignore()
                return
            self.closing = True
            with self.lock:
                self.stopping = True
            if self.runner is not None:
                try:
                    self.runner.request_stop()
                    self.runner.kill()
                except Exception:
                    pass
        self.closing = True
        for timer in ("_poll_timer", "_elapsed_timer", "_theme_timer",
                      "_save_timer"):
            timer_obj = getattr(self, timer, None)
            if timer_obj is not None:
                try:
                    timer_obj.stop()
                except Exception:
                    pass
        if getattr(self, "_native_filter", None) is not None:
            try:
                self.qapp.removeNativeEventFilter(self._native_filter)
            except Exception:
                pass
            self._native_filter = None
        self._save_settings()
        event.accept()
        QTimer.singleShot(0, self.qapp.quit)


def launch():
    """Create the QApplication, show the window and run the event loop."""
    if QApplication.instance() is None:
        _prepare_high_dpi()
    qapp = QApplication.instance() or QApplication(sys.argv)
    app = App(qapp)
    app.window.show()
    return qapp.exec_()

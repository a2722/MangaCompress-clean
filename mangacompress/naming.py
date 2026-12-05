# -*- coding: utf-8 -*-
"""Shared folder naming: adopt the original name after a successful run."""
import os
import time

from . import config
from .utils import wpath


def unique_sidecar(path, suffix):
    """Return a non-existing sibling: <path><suffix>, then _2, _3, ..."""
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


def rename_with_retry(src, dst, attempts=4):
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


def adopt_original_name(src, out):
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

    backup = unique_sidecar(src, config.ORIGINAL_SUFFIX)
    quarantine_old = out.rstrip("\\/") + "_ads_quarantine"
    quarantine_new = None

    rename_with_retry(src, backup)
    try:
        rename_with_retry(out, src)
    except Exception as exc:
        # Put the original back so the user never loses the source name.
        try:
            rename_with_retry(backup, src)
        except Exception as rollback_exc:
            raise RuntimeError(
                "改用原名失败且回滚失败；原版在 %s，输出在 %s；%s / %s"
                % (backup, out, exc, rollback_exc))
        raise

    if os.path.isdir(wpath(quarantine_old)):
        try:
            quarantine_new = unique_sidecar(src, "_ads_quarantine")
            rename_with_retry(quarantine_old, quarantine_new)
        except Exception:
            quarantine_new = None
    return backup, quarantine_new

# -*- coding: utf-8 -*-
"""Defaults and locations (no heavy imports)."""
import os

APP_NAME = "MangaCompress"
APPDATA = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
CFG_DIR = os.path.join(APPDATA, APP_NAME)
DEFAULT_STATE_DIR = os.path.join(CFG_DIR, "state")
DEFAULT_SAMPLES = os.path.join(CFG_DIR, "ad_samples.json")
SETTINGS_FILE = os.path.join(CFG_DIR, "settings.json")

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".jfif"}
JUNK_NAMES = {"thumbs.db", "desktop.ini", ".ds_store", "_ads_report.csv"}
JUNK_EXT = {".db", ".ini"}

DEFAULT_MAX_EDGE = 2000
DEFAULT_QC = 82          # colour JPEG quality
DEFAULT_QG = 85          # grayscale JPEG quality
DEFAULT_WORKERS = min(12, os.cpu_count() or 4)
DEFAULT_DHASH_THR = 6    # 64-bit dHash hamming distance
DEFAULT_PHASH_THR = 10   # 64-bit pHash hamming distance
MAX_NAME_BYTES = 240
SUFFIX = "_compressed"          # temporary/output suffix during processing
ORIGINAL_SUFFIX = "_original"   # backup name for the untouched original

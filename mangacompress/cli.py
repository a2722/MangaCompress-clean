# -*- coding: utf-8 -*-
"""Command line entry point (also used by the GUI as a subprocess)."""
import argparse
import os
import sys

from . import config
from .engine import run
from .utils import log, set_stop_file


def build_parser():
    ap = argparse.ArgumentParser(description="Manga folder compressor with ad detection")
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", default="")
    adopt = ap.add_mutually_exclusive_group()
    adopt.add_argument(
        "--adopt-original-name", dest="adopt_original_name",
        action="store_true", default=None,
        help="after success, rename output to the original folder name "
             "and keep the original as <name>_original")
    adopt.add_argument(
        "--no-adopt-original-name", dest="adopt_original_name",
        action="store_false",
        help="keep the suffixed output folder")

    ap.add_argument("--workers", type=int, default=config.DEFAULT_WORKERS)
    ap.add_argument("--max-edge", type=int, default=config.DEFAULT_MAX_EDGE)
    ap.add_argument("--qc", type=int, default=config.DEFAULT_QC)
    ap.add_argument("--qg", type=int, default=config.DEFAULT_QG)
    ap.add_argument("--ad-mode", choices=["none", "report", "move", "delete"], default="report")
    ap.add_argument("--qr-action", action="store_true", default=True)
    ap.add_argument("--no-qr-action", dest="qr_action", action="store_false")
    ap.add_argument("--no-qr", action="store_true")
    ap.add_argument("--samples", default="")
    ap.add_argument("--report-dir", default="",
                    help="CSV report directory (default: source folder)")
    ap.add_argument("--use-samples", action="store_true", default=True)
    ap.add_argument("--no-samples", dest="use_samples", action="store_false")
    ap.add_argument("--dhash-thr", type=int, default=config.DEFAULT_DHASH_THR)
    ap.add_argument("--phash-thr", type=int, default=config.DEFAULT_PHASH_THR)
    ap.add_argument("--state-dir", default="")
    ap.add_argument("--stop-file", default="")
    return ap


def main():
    args = build_parser().parse_args()
    set_stop_file(args.stop_file or None)
    if args.stop_file:
        try:
            os.remove(args.stop_file)
        except OSError:
            pass
    try:
        return run(args)
    except KeyboardInterrupt:
        log("interrupted")
        return 130


if __name__ == "__main__":
    sys.exit(main())

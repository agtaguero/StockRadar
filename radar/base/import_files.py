"""Shared text import and duplicate detection for local CSV previews."""

import csv
import hashlib
import io
import json

MAX_FILE = 12 * 1024**2


def csv_rows(raw):
    try:
        s = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        s = raw.decode("gb18030")
    if "\x00" in s:
        raise ValueError("请使用 UTF-8 或 GB18030 编码的 CSV")
    sep = max(
        (",", "\t", ";"),
        key=lambda sep: max((line.count(sep) for line in s.splitlines()[:25]), default=0),
    )
    yield from csv.reader(io.StringIO(s), delimiter=sep, strict=True)


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()

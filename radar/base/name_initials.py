"""Stock-name initials from the bundled pypinyin 0.55.0 dictionaries.

Only the default first reading and the longest phrase at each position are needed.
The installed app loads a flat string table, so a cyclic GC in the GUI does not
revisit the full set of nested pronunciation lists. No search terms are stored.
"""

import hashlib
import json
import os
import threading
import unicodedata
from importlib.util import find_spec
from pathlib import Path

NAME = "stockradar-initials.json"
# SHA256 of the sorted, UTF-8 first-letter table derived from the pinned dictionaries.
DIGEST = "7feb900c3c6267c8963e3319f6b6eaeebebc7d90d3c1162057a8821467009ae9"
_lock = threading.Lock()
_data = None


def _compile(root):
    def first(raw):
        return unicodedata.normalize("NFD", raw[0])[0]

    single = json.loads((root / "pinyin_dict.json").read_bytes())
    table = {chr(int(k)): first(v) for k, v in single.items()}
    phrases = json.loads((root / "phrases_dict.json").read_bytes())
    table.update({k: "".join(first(w[0]) for w in v) for k, v in phrases.items()})
    return table


def build(root):
    """Called only by the two release builders, never from a user profile."""
    body = json.dumps(_compile(root), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(body).hexdigest() != DIGEST:
        raise ValueError("首字母索引不匹配，请核对锁定的拼音词典及分词对照测试")
    (root / NAME).write_bytes(body)


def _location():
    return Path(find_spec("pypinyin").origin).parent


def read(root):
    raw = (root / NAME).read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("首字母索引校验未通过")
    return json.loads(raw)


def _load():
    try:
        if not os.environ.get("PYPINYIN_NO_PHRASES"):
            root = _location()
            try:
                table = read(root)
            except (OSError, ValueError):
                # Source trees and old installations have only the original dependency.
                table = _compile(root)
            return table, max(map(len, table))
    except (OSError, TypeError, KeyError, IndexError, ValueError, AttributeError, ImportError):
        pass
    return {}, 0


def _ensure():
    global _data
    if _data is None:
        with _lock:
            if _data is None:
                _data = _load()
    return _data


def warm():
    """Best effort on opening an old library. Only static dictionary data crosses threads."""
    if _data is None and not _lock.locked():
        try:
            threading.Thread(target=_ensure, name="initials50", daemon=True).start()
        except (RuntimeError, OSError):
            pass  # letters() can still load the dictionary on demand.


def letters(name):
    """Preserve case, non-Han characters and exchange prefixes exactly as before."""
    if not name or name.isascii():
        return name
    table, width = _ensure()
    if not width:
        from pypinyin import Style, lazy_pinyin

        return "".join(lazy_pinyin(name, style=Style.FIRST_LETTER))
    start = 0
    parts = []
    while start < len(name):
        for end in range(min(len(name), start + width), start, -1):
            word = table.get(name[start:end])
            if word:
                parts.append(word)
                start = end
                break
        else:
            parts.append(name[start])
            start += 1
    return "".join(parts)


if __name__ == "__main__":
    import sys

    build(Path(sys.argv[1]))

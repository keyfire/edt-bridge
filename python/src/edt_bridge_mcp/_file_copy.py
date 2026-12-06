"""Fast file copy: copy-on-write clone (Linux FICLONE) with fallback to shutil.copyfile."""
from __future__ import annotations

import os
import shutil
import sys

try:
    import fcntl
except ImportError:  # Windows and platforms without fcntl
    fcntl = None

#: Linux <linux/fs.h> FICLONE = _IOW(0x94, 9, int): instant CoW reflink on Btrfs, XFS, OverlayFS.
_FICLONE = 0x40049409


def _try_reflink(src, dst) -> bool:
    if sys.platform != "linux" or fcntl is None:
        return False
    if os.path.exists(dst) and os.path.samefile(src, dst):
        raise shutil.SameFileError(f"{src!r} and {dst!r} are the same file")
    with open(src, "rb") as source_stream:
        with open(dst, "wb") as target_stream:
            try:
                fcntl.ioctl(target_stream.fileno(), _FICLONE, source_stream.fileno())
                return True
            except OSError:
                return False


def fast_copyfile(src, dst):
    """Copy file contents from `src` to `dst`, using a CoW reflink on Linux when supported.

    Falls back to `shutil.copyfile` when the OS or filesystem does not support `FICLONE`
    (Windows, ext4, cross-device copies).
    """
    if _try_reflink(src, dst):
        return dst
    return shutil.copyfile(src, dst)

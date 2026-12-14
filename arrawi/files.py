"""Writing a file safely. Every file Arrawi writes (a page, a picture, a saved card, a draft of the documentation)
goes through write(): the new content is written to a spare file beside the real one and swapped in only when all
of it is on disk. A run that fails half way leaves the file that was there before, whole, and never half a page."""
import os
import tempfile

from .problem import ArrawiProblem


def write(path, content):
    """Write text or bytes to path, all or nothing. Returns path."""
    path = os.fspath(path)
    folder = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(folder):
        raise ArrawiProblem(f"there is no folder {folder} to save into.")
    binary = isinstance(content, (bytes, bytearray))
    handle, spare = tempfile.mkstemp(dir=folder, prefix="." + os.path.basename(path) + ".", suffix=".part")
    try:
        with (os.fdopen(handle, "wb") if binary else os.fdopen(handle, "w", encoding="utf-8", newline="")) as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        if os.path.exists(path):                             # the new file keeps the old one's permissions
            try:
                os.chmod(spare, os.stat(path).st_mode & 0o777)
            except OSError:
                pass
        else:
            mask = os.umask(0)
            os.umask(mask)
            os.chmod(spare, 0o666 & ~mask)
        os.replace(spare, path)                              # one step: readers see the old file or the new one
    except BaseException:
        try:
            os.unlink(spare)
        except OSError:
            pass
        raise
    return path

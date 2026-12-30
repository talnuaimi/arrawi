"""Writing a file safely. Every file Arrawi writes (a page, a picture, a saved card, a draft of the documentation)
goes through write(): the new content is written to a spare file beside the real one and swapped in only when all
of it is on disk. A run that fails half way leaves the file that was there before, whole, and never half a page."""
import os
import secrets

from .problem import ArrawiProblem


def _spare(folder, name):
    """A new, empty spare file in the folder, open for writing: (handle, path). It is made the way any new file is
    made, so the system gives it the permissions a new file of this user gets, and nothing that belongs to the whole
    program (its umask) is touched, not even for a moment. It is never an existing file: the name is new each time
    and the system refuses to open one that is already there."""
    for _ in range(100):
        spare = os.path.join(folder, f".{name}.{secrets.token_hex(8)}.part")
        try:
            return os.open(spare, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0), 0o666), spare
        except FileExistsError:
            continue
    raise ArrawiProblem(f"could not make a spare file in {folder} to save into.")


def write(path, content):
    """Write text or bytes to path, all or nothing. Returns path. What the system refuses (no permission, a full disk, a
    file held open by another program) is said in one sentence."""
    if isinstance(content, str):
        try:
            content = content.encode("utf-8")
        except UnicodeEncodeError as problem:
            raise ArrawiProblem(f"could not write {os.fspath(path)!r}: the text has a broken character ({problem.object[problem.start:problem.end]!r}). "
                                "Nothing was changed. Type that part again.") from problem
    try:
        return _write(path, content)
    except (OSError, ValueError) as problem:                 # ValueError: a name with a character no file name can have
        why = getattr(problem, "strerror", None) or str(problem)
        raise ArrawiProblem(f"could not write {os.fspath(path)!r}: {why}. Nothing was changed. Check the name, the folder and whether another "
                            "program has the file open.") from problem


def _write(path, content):
    path = os.fspath(path)
    folder = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(folder):
        raise ArrawiProblem(f"there is no folder {folder} to save into.")
    binary = isinstance(content, (bytes, bytearray))
    handle, spare = _spare(folder, os.path.basename(path))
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
        os.replace(spare, path)                              # one step: readers see the old file or the new one
    except BaseException:
        try:
            os.unlink(spare)
        except OSError:
            pass
        raise
    return path

"""Recoverable multi-file commits. A surviving journal always rolls back."""

import base64
import json
import os
from pathlib import Path
import tempfile
import threading


_locks = {}
_locks_guard = threading.Lock()


class CommitSyncError(RuntimeError):
    """The new pair is present, but persisting the commit point failed."""


def storage_lock(path):
    with _locks_guard:
        return _locks.setdefault(str(path.resolve()), threading.RLock())


def sync_directory(path):
    # Windows cannot open directories through os.open. File contents are
    # flushed by atomic_write before replacement on every platform.
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".generation_", delete=False) as output:
            temporary = output.name
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
        sync_directory(path.parent)
    finally:
        if temporary is not None and os.path.exists(temporary):
            os.unlink(temporary)


def recover(journal, targets):
    if not journal.exists():
        return
    old = json.loads(journal.read_text(encoding="utf-8"))
    expected = {str(path.resolve()) for path in targets}
    if set(old) != expected:
        raise ValueError("保存復旧記録の対象ファイルが一致しません")
    # Decode every entry before touching any file.
    restored = {Path(name): base64.b64decode(value, validate=True) if value is not None else None
                for name, value in old.items()}
    for path, data in restored.items():
        if data is None:
            path.unlink(missing_ok=True)
            if path.parent.exists():
                sync_directory(path.parent)
        else:
            atomic_write(path, data)
    journal.unlink()
    sync_directory(journal.parent)


def commit(journal, contents):
    targets = list(contents)
    recover(journal, targets)
    old = {str(path.resolve()): base64.b64encode(path.read_bytes()).decode("ascii") if path.exists() else None
           for path in targets}
    atomic_write(journal, json.dumps(old).encode("utf-8"))
    try:
        for path, data in contents.items():
            atomic_write(path, data)
        # Unlink is the commit point; before it a restart restores the old pair.
        journal.unlink()
    except Exception:
        recover(journal, targets)
        raise
    try:
        sync_directory(journal.parent)
    except OSError as exc:
        raise CommitSyncError("新しい会話・履歴の書込は完了しましたが、保存確定のディスク同期を確認できません。再読込が必要です") from exc

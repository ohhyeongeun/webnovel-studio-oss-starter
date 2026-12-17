#!/usr/bin/env python3
"""Docker entrypoint: fix data bind-mount ownership, then drop privileges.

Compose mounts ``./data`` over ``/app/data``. On a fresh Linux deployment
Docker creates that host directory as root, which hides the image-time
``chown`` and leaves ``appuser`` unable to create the SQLite database.
The same applies to root-owned data left by older root-running images.

So the container starts as root only long enough to hand the database
directory (and the files directly in it, e.g. ``webnovel.db`` and its
WAL/journal sidecars) to ``appuser``, then drops to that user before
exec-ing the real command. Starting the container with ``--user`` skips
the ownership fix and runs the command as that user directly.
"""

from __future__ import annotations

import os
import pwd
import sys
from pathlib import Path

APP_USER = "appuser"
DEFAULT_DB_PATH = "/app/data/webnovel.db"

# Never re-own a system directory, even if WEBNOVEL_DB_PATH points into one
# by mistake. The database directory is expected to be a dedicated mount
# such as /app/data.
_FORBIDDEN_DATA_DIRS = {
    Path("/"),
    Path("/app"),
    Path("/bin"),
    Path("/boot"),
    Path("/dev"),
    Path("/etc"),
    Path("/home"),
    Path("/lib"),
    Path("/lib64"),
    Path("/proc"),
    Path("/root"),
    Path("/run"),
    Path("/sbin"),
    Path("/sys"),
    Path("/usr"),
    Path("/var"),
}


def data_dir_from_env(env: dict[str, str] | None = None) -> Path:
    db_path = (os.environ if env is None else env).get(
        "WEBNOVEL_DB_PATH", DEFAULT_DB_PATH
    )
    return Path(db_path).expanduser().parent


def prepare_data_dir(data_dir: Path, uid: int, gid: int) -> None:
    """Create ``data_dir`` if needed and give it to ``uid``/``gid``.

    Only the directory itself and the entries directly inside it are
    re-owned, and symlinks are never followed (``lchown``), so a stray
    symlink in the data folder cannot redirect the ownership change to
    files outside the mount.
    """
    resolved = data_dir.resolve()
    if resolved in _FORBIDDEN_DATA_DIRS:
        raise ValueError(
            f"WEBNOVEL_DB_PATH의 폴더가 시스템 디렉터리입니다: {resolved}. "
            "/app/data 같은 전용 폴더를 사용하세요."
        )
    # 새로 만드는 상위 폴더까지 소유권을 넘겨야 appuser가 그 안으로 들어갈 수 있습니다.
    missing = []
    ancestor = data_dir
    while not ancestor.exists():
        missing.append(ancestor)
        if ancestor.parent == ancestor:
            break
        ancestor = ancestor.parent
    data_dir.mkdir(parents=True, exist_ok=True)
    for created in missing:
        os.chown(created, uid, gid)
    os.chown(data_dir, uid, gid)
    for entry in data_dir.iterdir():
        os.lchown(entry, uid, gid)


def drop_privileges(user: str = APP_USER) -> None:
    account = pwd.getpwnam(user)
    os.initgroups(user, account.pw_gid)
    os.setgid(account.pw_gid)
    os.setuid(account.pw_uid)
    os.environ["HOME"] = account.pw_dir
    os.environ["USER"] = user
    os.environ["LOGNAME"] = user


def main(argv: list[str] | None = None) -> None:
    command = list(sys.argv[1:] if argv is None else argv) or ["webnovel-studio"]
    if os.geteuid() == 0:
        account = pwd.getpwnam(APP_USER)
        try:
            prepare_data_dir(data_dir_from_env(), account.pw_uid, account.pw_gid)
        except (OSError, ValueError) as exc:
            print(f"데이터 폴더 권한을 준비하지 못했습니다: {exc}", file=sys.stderr)
            raise SystemExit(1) from exc
        drop_privileges(APP_USER)
    os.execvp(command[0], command)


if __name__ == "__main__":
    main()

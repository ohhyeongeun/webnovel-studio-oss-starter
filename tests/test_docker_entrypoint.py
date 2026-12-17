import importlib.util
import os
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


def load_entrypoint() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "docker_entrypoint", REPO_ROOT / "docker-entrypoint.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


entrypoint = load_entrypoint()


def test_data_dir_from_env() -> None:
    assert entrypoint.data_dir_from_env({}) == Path("/app/data")
    assert entrypoint.data_dir_from_env(
        {"WEBNOVEL_DB_PATH": "/srv/novels/webnovel.db"}
    ) == Path("/srv/novels")


def test_prepare_data_dir_chowns_dir_and_immediate_entries_only(
    tmp_path: Path, monkeypatch
) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "webnovel.db").write_bytes(b"db")
    nested = data_dir / "nested"
    nested.mkdir()
    (nested / "keep.txt").write_text("keep")
    outside = tmp_path / "outside.txt"
    outside.write_text("outside")
    (data_dir / "stray-link").symlink_to(outside)

    chowned: list[Path] = []
    lchowned: list[Path] = []
    monkeypatch.setattr(os, "chown", lambda p, uid, gid: chowned.append(Path(p)))
    monkeypatch.setattr(os, "lchown", lambda p, uid, gid: lchowned.append(Path(p)))

    entrypoint.prepare_data_dir(data_dir, 1000, 1000)

    assert chowned == [data_dir]
    assert set(lchowned) == {
        data_dir / "webnovel.db",
        nested,
        data_dir / "stray-link",
    }
    # 심볼릭 링크 대상과 하위 폴더 안 파일은 건드리지 않습니다.
    assert outside not in chowned + lchowned
    assert nested / "keep.txt" not in chowned + lchowned


def test_prepare_data_dir_creates_missing_parents(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "fresh" / "data"
    chowned: list[Path] = []
    monkeypatch.setattr(os, "chown", lambda p, uid, gid: chowned.append(Path(p)))
    monkeypatch.setattr(os, "lchown", lambda p, uid, gid: None)

    entrypoint.prepare_data_dir(data_dir, 1000, 1000)

    assert data_dir.is_dir()
    assert tmp_path / "fresh" in chowned
    assert data_dir in chowned


def test_prepare_data_dir_refuses_system_directory() -> None:
    with pytest.raises(ValueError, match="시스템 디렉터리"):
        entrypoint.prepare_data_dir(Path("/etc"), 1000, 1000)


def test_main_as_root_prepares_drops_and_execs(monkeypatch) -> None:
    calls: list = []
    monkeypatch.delenv("WEBNOVEL_DB_PATH", raising=False)
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setattr(
        entrypoint.pwd,
        "getpwnam",
        lambda name: SimpleNamespace(pw_uid=1000, pw_gid=1000, pw_dir="/home/appuser"),
    )
    monkeypatch.setattr(
        entrypoint,
        "prepare_data_dir",
        lambda path, uid, gid: calls.append(("prepare", path, uid, gid)),
    )
    monkeypatch.setattr(
        entrypoint, "drop_privileges", lambda user: calls.append(("drop", user))
    )
    monkeypatch.setattr(
        os, "execvp", lambda file, args: calls.append(("exec", file, args))
    )

    entrypoint.main(["webnovel-studio"])

    assert calls == [
        ("prepare", Path("/app/data"), 1000, 1000),
        ("drop", "appuser"),
        ("exec", "webnovel-studio", ["webnovel-studio"]),
    ]


def test_main_as_non_root_execs_directly(monkeypatch) -> None:
    calls: list = []
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    monkeypatch.setattr(
        entrypoint,
        "prepare_data_dir",
        lambda *args: calls.append(("prepare", args)),
    )
    monkeypatch.setattr(
        os, "execvp", lambda file, args: calls.append(("exec", file, args))
    )

    entrypoint.main([])

    assert calls == [("exec", "webnovel-studio", ["webnovel-studio"])]


def test_dockerfile_uses_entrypoint_without_fixed_user() -> None:
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert 'ENTRYPOINT ["python", "/app/docker-entrypoint.py"]' in dockerfile
    assert "COPY docker-entrypoint.py" in dockerfile
    # 고정 USER가 있으면 바인드 마운트 소유권을 고칠 수 없습니다.
    assert "\nUSER " not in dockerfile

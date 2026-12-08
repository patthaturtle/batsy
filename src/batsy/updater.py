"""GitHub release update checker and self-updater for Batsy."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
from typing import Callable, Optional
import urllib.error
import urllib.request

from batsy import GITHUB_REPO, __version__

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class UpdateCheckResult:
    """Result of checking GitHub for a newer Batsy release."""

    status: str  # "up_to_date", "update_available", "error"
    current_version: str
    latest_version: Optional[str] = None
    release_url: Optional[str] = None
    tag_name: Optional[str] = None
    error: Optional[str] = None


@dataclass(frozen=True)
class UpdateApplyResult:
    """Result of downloading and applying a Batsy update."""

    success: bool
    message: str
    restart_required: bool = False


def get_project_root() -> Path:
    """Return the root directory of the Batsy installation."""
    return Path(__file__).resolve().parent.parent.parent


def parse_version(version_str: str) -> tuple[int, ...]:
    """Parse a version tag like 'v1.2.3' or '1.2.3' into a comparable int tuple."""
    cleaned = version_str.strip().lstrip("vV")
    nums = [int(part) for part in re.findall(r"\d+", cleaned)]
    return tuple(nums) if nums else (0,)


def check_latest_release(
    repo: str = GITHUB_REPO,
    current_version: str = __version__,
    timeout: float = 5.0,
) -> UpdateCheckResult:
    """Synchronously query GitHub's latest release API for the given repository."""
    api_url = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"Batsy/{current_version}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        tag = str(payload.get("tag_name") or "").strip()
        html_url = str(
            payload.get("html_url") or f"https://github.com/{repo}/releases/latest"
        ).strip()
        if not tag:
            return UpdateCheckResult(
                status="error",
                current_version=current_version,
                error="No release tag found",
            )
        latest_clean = tag.lstrip("vV")
        if parse_version(latest_clean) > parse_version(current_version):
            return UpdateCheckResult(
                status="update_available",
                current_version=current_version,
                latest_version=latest_clean,
                release_url=html_url,
                tag_name=tag,
            )
        return UpdateCheckResult(
            status="up_to_date",
            current_version=current_version,
            latest_version=latest_clean,
            release_url=html_url,
            tag_name=tag,
        )
    except urllib.error.HTTPError as err:
        _LOGGER.debug("Update check HTTP error: %s", err)
        return UpdateCheckResult(
            status="error",
            current_version=current_version,
            error=f"HTTP {err.code}",
        )
    except Exception as err:
        _LOGGER.debug("Update check failed: %s", err)
        return UpdateCheckResult(
            status="error",
            current_version=current_version,
            error=str(err),
        )


def check_latest_release_async(
    on_complete: Callable[[UpdateCheckResult], None],
    repo: str = GITHUB_REPO,
    current_version: str = __version__,
    timeout: float = 5.0,
) -> threading.Thread:
    """Run check_latest_release in a background thread and deliver result on GLib main loop."""
    from gi.repository import GLib

    def _worker() -> None:
        result = check_latest_release(
            repo=repo,
            current_version=current_version,
            timeout=timeout,
        )
        GLib.idle_add(lambda: (on_complete(result), GLib.SOURCE_REMOVE)[1])

    thread = threading.Thread(target=_worker, name="batsy-update-check", daemon=True)
    thread.start()
    return thread


def _update_via_git(project_root: Path) -> UpdateApplyResult:
    """Update a git-cloned Batsy installation via fast-forward pull."""
    try:
        pull = subprocess.run(
            ["git", "-C", str(project_root), "pull", "--ff-only"],
            capture_output=True,
            text=True,
            timeout=30.0,
        )
        if pull.returncode == 0:
            return UpdateApplyResult(
                success=True,
                message="Updated via git",
                restart_required=True,
            )
        err_msg = (pull.stderr or pull.stdout or "git pull failed").strip().splitlines()[-1]
        return UpdateApplyResult(success=False, message=err_msg)
    except Exception as err:
        return UpdateApplyResult(success=False, message=str(err))


def _update_via_tarball(
    project_root: Path,
    tag_name: str,
    repo: str = GITHUB_REPO,
    timeout: float = 20.0,
) -> UpdateApplyResult:
    """Download and extract a GitHub release tarball over a non-git installation."""
    tarball_url = f"https://github.com/{repo}/archive/refs/tags/{tag_name}.tar.gz"
    req = urllib.request.Request(
        tarball_url,
        headers={"User-Agent": f"Batsy/{__version__}"},
    )
    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            archive_path = tmp_path / "release.tar.gz"
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                archive_path.write_bytes(resp.read())

            extract_dir = tmp_path / "extracted"
            extract_dir.mkdir()
            with tarfile.open(archive_path, "r:gz") as tf:
                tf.extractall(extract_dir, filter="data")

            subdirs = [p for p in extract_dir.iterdir() if p.is_dir()]
            if not subdirs:
                return UpdateApplyResult(success=False, message="Empty release archive")
            src_root = subdirs[0]

            # Copy updated source, assets, bin, and metadata (preserving user config.json/sleep_state.json)
            for item_name in ("src", "assets", "bin", "batsy.desktop", "install.sh", "pyproject.toml", "README.md", "LICENSE"):
                src_item = src_root / item_name
                dst_item = project_root / item_name
                if not src_item.exists():
                    continue
                if src_item.is_dir():
                    shutil.copytree(src_item, dst_item, dirs_exist_ok=True)
                else:
                    shutil.copy2(src_item, dst_item)

            launcher = project_root / "bin" / "batsy"
            if launcher.exists():
                launcher.chmod(0o755)

        return UpdateApplyResult(
            success=True,
            message=f"Updated to {tag_name}",
            restart_required=True,
        )
    except Exception as err:
        _LOGGER.warning("Tarball update failed: %s", err)
        return UpdateApplyResult(success=False, message=str(err))


def apply_update(
    tag_name: str,
    repo: str = GITHUB_REPO,
    project_root: Optional[Path] = None,
) -> UpdateApplyResult:
    """Apply an update using git pull (for git clones) or GitHub release tarball."""
    root = project_root or get_project_root()
    if (root / ".git").exists():
        return _update_via_git(root)
    return _update_via_tarball(root, tag_name=tag_name, repo=repo)


def apply_update_async(
    tag_name: str,
    on_complete: Callable[[UpdateApplyResult], None],
    repo: str = GITHUB_REPO,
    project_root: Optional[Path] = None,
) -> threading.Thread:
    """Run apply_update in a background thread and deliver result on GLib main loop."""
    from gi.repository import GLib

    def _worker() -> None:
        result = apply_update(tag_name=tag_name, repo=repo, project_root=project_root)
        GLib.idle_add(lambda: (on_complete(result), GLib.SOURCE_REMOVE)[1])

    thread = threading.Thread(target=_worker, name="batsy-update-apply", daemon=True)
    thread.start()
    return thread


def schedule_restart(project_root: Optional[Path] = None) -> None:
    """Spawn a detached relaunch of Batsy after a brief delay so the current instance can exit."""
    root = project_root or get_project_root()
    launcher = root / "bin" / "batsy"
    if launcher.exists():
        cmd = ["/bin/sh", "-c", 'sleep 0.5 && exec "$1"', "--", str(launcher)]
    else:
        cmd = ["/bin/sh", "-c", 'sleep 0.5 && exec "$1" -m batsy', "--", sys.executable]
    subprocess.Popen(cmd, start_new_session=True)

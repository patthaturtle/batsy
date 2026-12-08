"""GitHub release update checker for Batsy."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import re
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
    error: Optional[str] = None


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
            )
        return UpdateCheckResult(
            status="up_to_date",
            current_version=current_version,
            latest_version=latest_clean,
            release_url=html_url,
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

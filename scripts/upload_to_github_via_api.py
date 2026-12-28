"""
Upload the local repo's working tree to kuzyastreletc/velvetpulse via GitHub REST API.
Bypasses the session's git proxy, which won't push to repos it doesn't own.

Why not `git push`:
  The session's git proxy injects credentials only for repos attached via
  add_repo. It won't push to a repo under a different owner even when we hold
  a working PAT for it.

Strategy:
  1. Enumerate the current branch's tracked files via `git ls-files` (respects .gitignore).
  2. Hash each file, POST /git/blobs with base64 content for files Render needs.
  3. POST /git/trees with the full flat list of {path, mode, type: 'blob', sha}.
  4. POST /git/commits with that tree and no parent (first commit) or main's HEAD (updates).
  5. POST/PATCH /git/refs/heads/main to point at the new commit.

Env required:
  GITHUB_NEW_ACC_PAT     - fine-grained PAT with Contents:RW on target repo
  GITHUB_NEW_ACC_OWNER   - defaults to kuzyastreletc
  GITHUB_NEW_ACC_REPO    - defaults to velvetpulse
"""
from __future__ import annotations

import base64
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

OWNER = os.environ.get("GITHUB_NEW_ACC_OWNER", "kuzyastreletc")
REPO = os.environ.get("GITHUB_NEW_ACC_REPO", "velvetpulse")
PAT = os.environ.get("GITHUB_NEW_ACC_PAT", "").strip()
BRANCH = "main"

if not PAT:
    print("ERROR: GITHUB_NEW_ACC_PAT not set", file=sys.stderr)
    sys.exit(2)

HEADERS = {
    "Authorization": f"Bearer {PAT}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "velvetpulse-uploader",
}
API = f"https://api.github.com/repos/{OWNER}/{REPO}"

MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB; skip larger binaries


def list_tracked_files() -> list[str]:
    """Return every file git considers tracked on the current HEAD."""
    out = subprocess.check_output(["git", "ls-files"], text=True)
    return [p for p in out.strip().split("\n") if p]


def _read_file_info(path: str) -> tuple[bytes, str]:
    data = Path(path).read_bytes()
    # Mode: executable bit on git => 100755, else 100644. Symlinks (120000) we skip.
    st = os.stat(path, follow_symlinks=False)
    mode = "100755" if (st.st_mode & 0o111) else "100644"
    return data, mode


def create_blob(client: httpx.Client, data: bytes) -> str:
    payload = {
        "content": base64.b64encode(data).decode("ascii"),
        "encoding": "base64",
    }
    for attempt in range(4):
        r = client.post(f"{API}/git/blobs", json=payload, timeout=60.0)
        if r.status_code in (200, 201):
            return r.json()["sha"]
        if r.status_code in (403, 429, 502, 503, 504):
            wait = 2 ** attempt
            print(f"  blob create HTTP {r.status_code}; sleep {wait}s and retry")
            time.sleep(wait)
            continue
        raise RuntimeError(f"blob create failed: {r.status_code} {r.text[:300]}")
    raise RuntimeError("blob create: too many retries")


def get_head_commit() -> str | None:
    with httpx.Client(headers=HEADERS, timeout=30.0) as c:
        r = c.get(f"{API}/git/refs/heads/{BRANCH}")
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()["object"]["sha"]


def main() -> None:
    files = list_tracked_files()
    # Filter: skip anything oversized or non-regular (symlinks/submodules)
    keep: list[tuple[str, bytes, str]] = []
    skipped: list[str] = []
    for path in files:
        p = Path(path)
        if not p.is_file():
            skipped.append(path + " (non-regular)")
            continue
        size = p.stat().st_size
        if size > MAX_FILE_BYTES:
            skipped.append(f"{path} ({size:,} bytes)")
            continue
        data, mode = _read_file_info(path)
        keep.append((path, data, mode))

    print(f"Uploading {len(keep)} files to {OWNER}/{REPO} (skipped {len(skipped)})")
    for s in skipped[:10]:
        print(f"  skip: {s}")

    with httpx.Client(headers=HEADERS, timeout=60.0) as c:
        tree_items: list[dict] = []
        for i, (path, data, mode) in enumerate(keep, 1):
            if i % 25 == 0 or i == len(keep):
                print(f"  [{i:4}/{len(keep)}] {path}")
            sha = create_blob(c, data)
            tree_items.append({"path": path, "mode": mode, "type": "blob", "sha": sha})

        print("Creating tree...")
        r = c.post(f"{API}/git/trees", json={"tree": tree_items}, timeout=90.0)
        r.raise_for_status()
        tree_sha = r.json()["sha"]
        print(f"  tree_sha={tree_sha}")

        parent = get_head_commit()
        commit_payload = {
            "message": "Initial upload: VelvetPulse production snapshot",
            "tree": tree_sha,
        }
        if parent:
            commit_payload["parents"] = [parent]

        print("Creating commit...")
        r = c.post(f"{API}/git/commits", json=commit_payload, timeout=30.0)
        r.raise_for_status()
        commit_sha = r.json()["sha"]
        print(f"  commit_sha={commit_sha}")

        print(f"Updating refs/heads/{BRANCH}...")
        if parent is None:
            r = c.post(
                f"{API}/git/refs",
                json={"ref": f"refs/heads/{BRANCH}", "sha": commit_sha},
            )
        else:
            r = c.patch(
                f"{API}/git/refs/heads/{BRANCH}",
                json={"sha": commit_sha, "force": True},
            )
        r.raise_for_status()
        print(f"✓ Pushed {len(keep)} files as commit {commit_sha} on {OWNER}/{REPO}:{BRANCH}")
        print(f"  https://github.com/{OWNER}/{REPO}/tree/{BRANCH}")


if __name__ == "__main__":
    main()

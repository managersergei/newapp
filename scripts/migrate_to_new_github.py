"""
Migrate the project to a new GitHub account using that account's Personal Access Token.

Reads GITHUB_NEW_ACC_PAT + GITHUB_NEW_ACC_OWNER from env (set in .env.local).
Creates a private repo `velvetpulse` in the new account, pushes current branch + main,
and prints the new HTTPS URL.

CLI:
  python scripts/migrate_to_new_github.py
"""
from __future__ import annotations

import os
import subprocess
import sys

import httpx


def main() -> None:
    pat = os.environ.get("GITHUB_NEW_ACC_PAT", "").strip()
    owner = os.environ.get("GITHUB_NEW_ACC_OWNER", "").strip()
    repo = os.environ.get("GITHUB_NEW_REPO_NAME", "velvetpulse").strip()
    if not pat or not owner:
        print("ERROR: set GITHUB_NEW_ACC_PAT + GITHUB_NEW_ACC_OWNER in .env.local", file=sys.stderr)
        sys.exit(2)

    with httpx.Client(timeout=30.0, headers={
        "Authorization": f"Bearer {pat}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }) as c:
        # 1. Create private repo under the new owner (user or org).
        check = c.get(f"https://api.github.com/repos/{owner}/{repo}")
        if check.status_code == 404:
            r = c.post(
                "https://api.github.com/user/repos",
                json={
                    "name": repo,
                    "description": "VelvetPulse — Telegram AI companion (21+)",
                    "private": True,
                    "has_issues": True,
                    "has_projects": False,
                    "has_wiki": False,
                    "auto_init": False,
                },
            )
            if r.status_code >= 300:
                print(f"Create repo failed: {r.status_code}\n{r.text}", file=sys.stderr)
                sys.exit(3)
            print(f"✓ Created private repo {owner}/{repo}")
        else:
            print(f"Repo {owner}/{repo} already exists; pushing current branch anyway.")

    # 2. Push the current branch to the new remote.
    remote_url = f"https://{owner}:{pat}@github.com/{owner}/{repo}.git"
    print(f"Pushing to {owner}/{repo}...")
    subprocess.run(["git", "remote", "remove", "newacc"], check=False, capture_output=True)
    subprocess.run(["git", "remote", "add", "newacc", remote_url], check=True)
    # Push current branch + all tags
    current_branch = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    subprocess.run(["git", "push", "newacc", f"{current_branch}:main", "--force"], check=True)
    subprocess.run(["git", "push", "newacc", "--tags"], check=False)
    subprocess.run(["git", "remote", "remove", "newacc"], check=True)

    print()
    print(f"🔥 Done. New home: https://github.com/{owner}/{repo}")
    print(f"   Default branch on new repo: main (pushed from {current_branch})")


if __name__ == "__main__":
    main()

"""Git operations on the project workspace (never on anything else).

Package is named `vcs` (not `git`) so it cannot shadow third-party `git`
modules. There is intentionally no push/reset/clean here: history is never
destroyed automatically.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from ..errors import GitError
from ..observability import EventLog
from ..secret_guard import PROTECTED_PATTERNS, is_protected_path

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
DEFAULT_GITIGNORE = "\n".join([
    "# Added by AI Project Lab - secrets must never be committed",
    *PROTECTED_PATTERNS,
    "!.env.example",
    "",
    "__pycache__/", "*.pyc", ".pytest_cache/", ".venv/", "venv/", "node_modules/", "dist/", "build/",
    "graphify-out/",
    "",
])
REQUIRED_IGNORES = ("graphify-out/",)


class GitManager:
    def __init__(self, root: Path, *, log: EventLog | None = None,
                 author_name: str = "AI Project Lab", author_email: str = "ai-lab@localhost"):
        self.root = Path(root).resolve()
        self.log = log
        self.author = (author_name, author_email)

    def _git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        try:
            proc = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise GitError(f"git {args[0]} failed to run: {exc}") from exc
        if check and proc.returncode != 0:
            raise GitError(f"git {' '.join(args[:2])}: {proc.stderr.strip()[:500]}")
        return proc

    def is_repo(self) -> bool:
        return (self.root / ".git").exists()

    def ensure_repo(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        if not self.is_repo():
            self._git("init", "-q")
            self._event("init")
        gitignore = self.root / ".gitignore"
        if not gitignore.exists():
            gitignore.write_text(DEFAULT_GITIGNORE, encoding="utf-8")
        else:  # upgrade .gitignore files created by older versions or by the user
            current = gitignore.read_text(encoding="utf-8")
            missing = [line for line in REQUIRED_IGNORES if line not in current.splitlines()]
            if missing:
                gitignore.write_text(current.rstrip("\n") + "\n" + "\n".join(missing) + "\n", encoding="utf-8")

    def head(self) -> str | None:
        proc = self._git("rev-parse", "--verify", "-q", "HEAD", check=False)
        return proc.stdout.strip() or None if proc.returncode == 0 else None

    def status(self) -> str:
        return self._git("status", "--porcelain").stdout

    def log_lines(self, limit: int = 20) -> str:
        if not self.head():
            return ""
        return self._git("log", f"-{limit}", "--oneline").stdout

    def _stage_all(self) -> list[str]:
        """Stage everything, then unstage any secret file that slipped past .gitignore."""
        self._git("add", "-A")
        staged = self._git("diff", "--cached", "--name-only").stdout.splitlines()
        blocked = [f for f in staged if is_protected_path(f)]
        for path in blocked:
            self._git("rm", "--cached", "-q", "--ignore-unmatch", "--", path)
        if blocked:
            self._event("secret_unstaged", result="blocked", files=blocked)
        return blocked

    def diff(self, base: str | None = None, max_chars: int = 40000) -> str:
        """Everything that changed since `base` (default: empty tree), including new files."""
        self._stage_all()
        text = self._git("diff", "--cached", base or EMPTY_TREE, "--").stdout
        if len(text) > max_chars:
            stat = self._git("diff", "--cached", "--stat", base or EMPTY_TREE, "--").stdout
            text = f"[diff truncated: {len(text)} chars]\n{stat}\n{text[:max_chars]}"
        return text

    def changed_files(self, base: str | None = None) -> list[str]:
        """Files added or modified since `base` (default: empty tree), deletions excluded."""
        self._stage_all()
        out = self._git("diff", "--cached", "--name-only", "--diff-filter=AMR", base or EMPTY_TREE, "--").stdout
        return [line.strip() for line in out.splitlines() if line.strip()]

    def restore_to(self, sha: str) -> dict:
        """Put the working tree back to `sha` WITHOUT touching history (no reset, no branch moves).

        Tracked files are restored to their content at `sha`; files added after it are removed.
        """
        if not sha or not all(c in "0123456789abcdef" for c in sha.lower()):
            raise GitError("invalid checkpoint id")
        self._stage_all()
        added = self._git("diff", "--cached", "--name-only", "--diff-filter=A", sha, "--").stdout.split()
        self._git("checkout", sha, "--", ".")
        for rel in added:
            path = (self.root / rel).resolve()
            if path.is_relative_to(self.root) and path.is_file():
                path.unlink()
        self._stage_all()
        self._event("restore", result=sha, removed=added)
        return {"restored_to": sha, "removed": added}

    def pending_files(self) -> list[str]:
        """Files a checkpoint would commit now (added/modified vs HEAD, after staging)."""
        self._stage_all()
        base = self.head() or EMPTY_TREE
        out = self._git("diff", "--cached", "--name-only", "--diff-filter=AMR", base, "--").stdout
        return [line.strip() for line in out.splitlines() if line.strip()]

    def checkpoint(self, message: str) -> str | None:
        """Commit current state. Returns the new sha, or None if nothing changed."""
        self._stage_all()
        if not self._git("diff", "--cached", "--name-only").stdout.strip():
            return None
        subject = " ".join(message.split()) or "checkpoint"
        if not subject.startswith("ai-lab:"):
            subject = f"ai-lab: {subject}"
        if len(subject) > 72:  # cut at a word boundary
            subject = subject[:72].rsplit(" ", 1)[0].rstrip(",;:") + "..."
        # --no-verify: hooks would run code outside the command policy.
        self._git("-c", f"user.name={self.author[0]}", "-c", f"user.email={self.author[1]}",
                  "commit", "-q", "--no-verify", "-m", subject)
        sha = self.head()
        self._event("commit", result=sha, message=subject)
        return sha

    def _event(self, action: str, **fields) -> None:
        if self.log:
            self.log.event("git", action, **fields)

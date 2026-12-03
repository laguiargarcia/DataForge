"""Mirror a workspace of a release onto prod, leaving prod's own files alone (df-bsb2.2.6.2).

    python3 scripts/prod/mirror_workspace.py <release workspace dir> <prod workspace dir> <backup dir>
    python3 scripts/prod/mirror_workspace.py --undo <prod workspace dir> <backup dir>

scripts/prod/deploy.sh runs it after update-prod installed the release, with the workspace from the
same commit (git archive), so prod's engine and workspace come from one commit.

- Every file of the release is copied over prod's copy; a file the last mirror wrote and the release
  no longer has is deleted. The list of what the mirror wrote is MANIFEST in the prod workspace; a
  file prod has and the manifest does not name (data, settings, anything made there) is never
  touched. Without a manifest nothing is deleted.
- LOCAL paths are prod's own even if a release carried one: never written, never deleted.
- While the prod workspace is still a git checkout (a .git in it) nothing is mirrored: the switch
  from that checkout is done by hand once (df-bsb2.2.6.3).
- Any failure puts back every file it changed (from the backup dir) and exits 1, so the caller can
  roll back the engine too.
- A mirror that went through leaves JOURNAL in the backup dir (what it created and what it saved);
  --undo reads it and puts prod's workspace back as it was before that mirror. deploy.sh runs it
  when a later step fails, the smoke test of the ninho server included, so the workspace goes back
  with the engine (df-8x0m.23.67).

Exit codes: 0 mirrored or nothing to do, 1 failed (prod's workspace is as it was), 2 bad arguments.
Standard library only: it runs on the WSL system Python, outside any venv.
"""
import shutil
import sys
from pathlib import Path, PurePosixPath

MANIFEST = ".mirrored-files"
JOURNAL = ".mirror-journal"
LOCAL_DIRS = ("data", "report", "triggers", "deploy/.ledger", ".venv", ".git")
# config/investments.yaml is GetFinance's retired holdings map (df-jppv.8): no release has it and
# the pipeline no longer reads it, but prod's own copy, with real values, may still exist there.
LOCAL_FILES = (".env", "dataforge.db", "config/investments.yaml", MANIFEST)
CACHE_DIRS = ("__pycache__", ".pytest_cache", "node_modules")


def is_local(rel: str) -> bool:
    """True for a path (relative, '/'-separated) that belongs to prod and never to a release."""
    parts = PurePosixPath(rel).parts
    if rel in LOCAL_FILES or any(part in CACHE_DIRS for part in parts):
        return True
    return any(rel == d or rel.startswith(d + "/") for d in LOCAL_DIRS)


def release_files(src: Path) -> list[str]:
    return sorted(p.relative_to(src).as_posix() for p in src.rglob("*") if p.is_file())


def read_manifest(dst: Path) -> set[str]:
    path = dst / MANIFEST
    if not path.is_file():
        return set()
    return {line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}   # NOSONAR S8707: the operator's own path (see mirror())


class Mirror:
    """One mirror run; remembers each change so undo() can put prod back as it was."""

    def __init__(self, src: Path, dst: Path, backup: Path):
        self.src, self.dst, self.backup = src, dst, backup
        self.saved: list[str] = []     # files that existed in dst, copied to backup before the change
        self.created: list[str] = []   # files that did not exist in dst

    def save(self, rel: str) -> None:
        target = self.dst / rel
        if target.exists():
            (self.backup / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, self.backup / rel)
            self.saved.append(rel)
        else:
            self.created.append(rel)

    def write(self, rel: str) -> bool:
        source, target = self.src / rel, self.dst / rel
        if target.is_file() and target.read_bytes() == source.read_bytes():
            return False
        self.save(rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        return True

    def delete(self, rel: str) -> bool:
        target = self.dst / rel
        if not target.is_file():
            return False
        self.save(rel)
        target.unlink()
        self._drop_empty_parents(target)
        return True

    def _drop_empty_parents(self, path: Path) -> None:
        parent = path.parent
        while parent != self.dst and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent

    def undo(self) -> None:
        for rel in self.created:
            (self.dst / rel).unlink(missing_ok=True)
            self._drop_empty_parents(self.dst / rel)
        for rel in self.saved:
            (self.dst / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.backup / rel, self.dst / rel)

    def keep_journal(self) -> None:
        self.backup.mkdir(parents=True, exist_ok=True)
        lines = [f"created {rel}" for rel in self.created] + [f"saved {rel}" for rel in self.saved]
        (self.backup / JOURNAL).write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")

    @classmethod
    def from_journal(cls, dst: Path, backup: Path) -> "Mirror":
        run = cls(dst, dst, backup)
        for line in (backup / JOURNAL).read_text(encoding="utf-8").splitlines():   # NOSONAR S8707: the operator's own path (see mirror())
            kind, rel = line.split(" ", 1)
            (run.created if kind == "created" else run.saved).append(rel)
        return run


def mirror(src: Path, dst: Path, backup: Path) -> int:
    if not src.is_dir():
        print(f"mirror: the release has no {src.name} workspace, nothing mirrored")
        return 0
    if (dst / ".git").exists():
        print(f"mirror: {dst} is still a git checkout, not mirrored (switch it by hand: df-bsb2.2.6.3)")
        return 0
    files = release_files(src)
    carried = [rel for rel in files if is_local(rel) and not set(PurePosixPath(rel).parts) & set(CACHE_DIRS)]
    for rel in carried:
        print(f"mirror: {rel} is prod's own, the release's copy is ignored", file=sys.stderr)
    files = [rel for rel in files if not is_local(rel)]
    gone = sorted(read_manifest(dst) - set(files))
    run = Mirror(src, dst, backup)
    try:
        # Sonar S8707 (path traversal via command-line argument) is a false positive: the three paths
        # are the operator's, built by deploy.sh from its own work folder and prod.env, and copying
        # into the prod folder they name is this script's whole job.
        dst.mkdir(parents=True, exist_ok=True)   # NOSONAR
        written = sum(run.write(rel) for rel in files)
        deleted = sum(run.delete(rel) for rel in gone if not is_local(rel))
        manifest = dst / MANIFEST
        run.save(MANIFEST)
        manifest.write_text("".join(f"{rel}\n" for rel in files), encoding="utf-8")   # NOSONAR S8707: the operator's own path (see mirror())
        run.keep_journal()
    except OSError as exc:
        print(f"mirror: FAILED ({exc}); putting {dst} back as it was", file=sys.stderr)
        run.undo()
        return 1
    print(f"mirror: {dst}: {written} written, {deleted} deleted, {len(files) - written} unchanged")
    return 0


def undo(dst: Path, backup: Path) -> int:
    """Puts prod's workspace back as it was before the mirror whose JOURNAL is in backup."""
    if not (backup / JOURNAL).is_file():
        print(f"mirror: no {JOURNAL} in {backup}, nothing to undo")
        return 0
    try:
        Mirror.from_journal(dst, backup).undo()
    except (OSError, ValueError) as exc:   # ValueError: a journal line that is not "<kind> <path>"
        print(f"mirror: undo FAILED ({exc}); {dst} needs a look", file=sys.stderr)
        return 1
    (backup / JOURNAL).unlink()   # NOSONAR S8707: the operator's own path (see mirror())
    print(f"mirror: {dst} is back as it was before the mirror")
    return 0


def _usage() -> int:
    print("\n".join(line.strip() for line in __doc__.strip().splitlines()[2:4]), file=sys.stderr)
    return 2


def main(argv: list[str]) -> int:
    if argv[:1] == ["--undo"]:
        if len(argv) != len(("--undo", "dst", "backup")):
            return _usage()
        return undo(Path(argv[1]), Path(argv[2]))
    if len(argv) != len(("src", "dst", "backup")):
        return _usage()
    return mirror(Path(argv[0]), Path(argv[1]), Path(argv[2]))

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

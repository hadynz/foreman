"""Choose expensive steps using the whole pushed range or the PR merge diff."""
import os
import subprocess


def scope(paths):
    # Only known independent trees may skip a check. New roots run everything.
    def outside(*prefixes):
        return not paths or any(not p.startswith(prefixes) for p in paths)

    return {
        "pytest": outside(b"console/", b"docs/"),
        "browser": outside(b"console/", b"docs/", b"engine/"),
        "workbench": outside(b"console/", b"docs/", b"engine/")
        or b"engine/factory/cli.py" in paths,
    }


if __name__ == "__main__":
    before = os.environ["BEFORE"]
    paths = []
    if before and before.strip("0"):
        # Disable rename detection to include the old and new paths. A diff error fails CI.
        paths = subprocess.check_output(
            ["git", "diff", "--no-renames", "--name-only", "-z", before, "HEAD", "--"]
        ).split(b"\0")[:-1]
    for name, run in scope(paths).items():
        print(f"{name}={str(run).lower()}")

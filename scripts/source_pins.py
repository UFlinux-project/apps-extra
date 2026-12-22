"""Validate source pins and downstream patches before updating a recipe."""
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile

COMMIT = r"[0-9a-f]{40}"


def tagged_commit(repo, release_tag):
    tag = f"refs/tags/{release_tag}"
    peeled = tag + "^{}"
    result = subprocess.run(
        ["git", "ls-remote", "--exit-code", f"https://github.com/{repo}.git", tag, peeled],
        check=True, capture_output=True, text=True, timeout=120)
    refs = {ref: sha for sha, ref in (line.split("\t") for line in result.stdout.splitlines())}
    commit = refs.get(peeled) or refs.get(tag, "")
    if not re.fullmatch(COMMIT, commit):
        raise ValueError(f"could not resolve {release_tag} to a commit")
    return commit


def check_patches(archive, root, recipe):
    """Apply the recipe patches in order before accepting a new source pin."""
    sources = re.search(r'^source="([^"]+)"', recipe.read_text(), re.M)[1].split()
    with tempfile.TemporaryDirectory() as work:
        for name in sources:
            if not name.endswith(".patch"):
                continue
            patch = recipe.parent / name
            for target in re.findall(r"^--- a/(\S+)", patch.read_text(), re.M):
                path = Path(work) / target
                if Path(target).is_absolute() or ".." in Path(target).parts:
                    raise ValueError(f"Invalid patch path: {target}")
                if not path.exists():
                    member = archive.getmember(f"{root}/{target}")
                    if not member.isfile():
                        raise ValueError(f"Expected regular file: {target}")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(archive.extractfile(member).read())
            subprocess.run(["git", "apply", str(patch)], cwd=work, check=True)


def replace_recipe(recipe, original, updated):
    """Replace the source pin and checksum together."""
    if recipe.read_text() != original:
        raise ValueError("APKBUILD changed during the update")
    fd, name = tempfile.mkstemp(dir=recipe.parent, suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(updated)
        temporary.chmod(stat.S_IMODE(recipe.stat().st_mode))
        temporary.replace(recipe)
    finally:
        temporary.unlink(missing_ok=True)

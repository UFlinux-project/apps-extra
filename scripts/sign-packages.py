#!/usr/bin/env python3
"""Replace verified disposable signatures with the UFLinux release signature."""
import os
from pathlib import Path
import subprocess
import tempfile

import apk3

ROOT = Path(__file__).resolve().parents[1]
apk = apk3.binary()
public = ROOT / "keys" / apk3.KEY
packages = ROOT / "out/packages"

with tempfile.TemporaryDirectory() as work:
    private = Path(work) / "signing"
    private.touch(mode=0o600)
    private.write_text(os.environ.pop("APK_SIGNING_PRIVATE_KEY").strip() + "\n")
    if subprocess.check_output(["openssl", "pkey", "-in", private, "-pubout"]) != public.read_bytes():
        raise ValueError("Incorrect signing key")

    trust = Path(work) / "build"
    trust.mkdir()
    for path in sorted(packages.glob("*/*.apk")):
        apk3.require(path)
        # Bind the temporary public key to the name used by apk3.pack.
        sidecar = path.with_suffix(".pub")
        (trust / "build.pub").write_bytes(sidecar.read_bytes())
        subprocess.run([apk, "--keys-dir", trust, "verify", path], check=True)
        subprocess.run([apk, "adbsign", "--allow-untrusted", "--reset-signatures", "--compression",
                        "zstd:9", "--sign-key", private, path], check=True)
        subprocess.run([apk, "--keys-dir", public.parent, "verify", path], check=True)
        sidecar.unlink()

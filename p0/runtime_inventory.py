"""Record installed packaging distributions and bundled wheels without importing them."""
import importlib.metadata
import json
import platform
import re
import subprocess
import sysconfig
from pathlib import Path

PACKAGES = {"pip", "setuptools", "wheel"}


def inventory():
    installed = []
    for dist in importlib.metadata.distributions():
        name = (dist.metadata.get("Name") or "").lower()
        if name in PACKAGES:
            installed.append({"name": name, "version": dist.version, "root": str(dist.locate_file(""))})
    roots = {Path(sysconfig.get_path(key)) for key in ("stdlib", "purelib", "platlib")}
    candidates = set()
    pattern = re.compile(r"^(?:pip|setuptools|wheel)[-_.]", re.IGNORECASE)
    for root in roots:
        for path in root.rglob("*"):
            if pattern.match(path.name) and (
                path.suffix == ".whl" or path.name.endswith((".dist-info", ".egg-info"))
            ):
                candidates.add(str(path))
    status = subprocess.check_output(
        ["dpkg-query", "-W", "-f=${Package}\t${Version}\t${db:Status-Status}\n"], text=True,
    )
    os_packages = {}
    for line in status.splitlines():
        package, version, state = line.split("\t")
        if state == "installed":
            os_packages[package] = version
    return {
        "os_packages": os_packages,
        "python": platform.python_version(), "installed": sorted(installed, key=lambda item: (item["name"], item["version"], item["root"])),
        "filesystem_candidates": sorted(candidates), "scope": sorted(str(root) for root in roots),
        "scanner_disposition": "requires_manual_review",
    }


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2))

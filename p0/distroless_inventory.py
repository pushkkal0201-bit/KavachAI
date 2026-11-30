"""Read installed Debian status metadata without requiring a package manager."""
import importlib.metadata
import json
import platform
from pathlib import Path


def inventory():
    directory = Path("/var/lib/dpkg")
    sources = [directory / "status", *sorted((directory / "status.d").glob("*"))]
    packages = {}
    for path in sources:
        if not path.is_file():
            continue
        for record in path.read_text(encoding="utf-8").split("\n\n"):
            fields = dict(line.split(": ", 1) for line in record.splitlines()
                          if line and not line[0].isspace() and ": " in line)
            if "Package" not in fields or "Version" not in fields:
                continue
            if fields.get("Status", "install ok installed") != "install ok installed":
                continue
            name, version = fields["Package"], fields["Version"]
            if name in packages and packages[name] != version:
                raise ValueError("Ambiguous installed package version")
            packages[name] = version
    if not packages:
        raise ValueError("No installed Debian package metadata found")
    installed = sorted(
        [{"name": (dist.metadata.get("Name") or "").lower(),
          "version": dist.version, "root": str(dist.locate_file(""))}
         for dist in importlib.metadata.distributions()],
        key=lambda item: (item["name"], item["version"], item["root"]),
    )
    if not installed:
        raise ValueError("No installed Python distributions found")
    return {"os_packages": packages, "python": platform.python_version(),
            "installed": installed, "filesystem_candidates": [],
            "scope": ["Debian status metadata", "Python importlib.metadata"],
            "scanner_disposition": "requires_manual_review"}


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2))

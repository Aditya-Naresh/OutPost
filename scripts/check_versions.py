#!/usr/bin/env python3
"""Fail when pinned versions drift from versions.json (the spec's version register)."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def requirement_pins() -> dict[str, str]:
    pins: dict[str, str] = {}
    for path in (ROOT / "backend" / "requirements").glob("*.txt"):
        for line in path.read_text().splitlines():
            match = re.match(r"^([A-Za-z0-9_.\-]+)(?:\[[^\]]+\])?==([^\s#]+)", line.strip())
            if match:
                pins[match.group(1).lower()] = match.group(2)
    return pins


def main() -> int:
    register = json.loads((ROOT / "versions.json").read_text())
    errors: list[str] = []

    pins = requirement_pins()
    for name, version in register["python"].items():
        actual = pins.get(name.lower())
        if actual != version:
            errors.append(f"python {name}: register {version}, requirements {actual}")

    package = json.loads((ROOT / "mobile" / "package.json").read_text())
    deps = {**package.get("dependencies", {}), **package.get("devDependencies", {})}
    for name, version in register["npm"].items():
        actual = deps.get(name)
        if actual != version:
            errors.append(f"npm {name}: register {version}, package.json {actual}")
    for name, version in deps.items():
        if not re.fullmatch(r"\d+\.\d+\.\d+(-[\w.]+)?", version):
            errors.append(f"npm {name}: '{version}' is not an exact pin")

    compose = (ROOT / "docker-compose.yml").read_text()
    dockerfile = (ROOT / "backend" / "Dockerfile").read_text()
    for key, image in register["images"].items():
        if image not in compose and image not in dockerfile:
            errors.append(f"image {key}: {image} not used by docker-compose.yml or Dockerfile")

    for error in errors:
        print(f"DRIFT: {error}")
    if not errors:
        print("All pinned versions match versions.json")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

"""Print pip arguments for the Home Assistant components the tests load.

Versions follow Home Assistant's own constraints file.
"""

import json
from pathlib import Path

import homeassistant.components as components

ROOT = Path(components.__file__).parent
COMPONENTS = ["bluetooth", "usb"]

print("-c", ROOT.parent / "package_constraints.txt")

for name in COMPONENTS:
    for req in json.loads((ROOT / name / "manifest.json").read_text()).get("requirements", []):
        print(req)

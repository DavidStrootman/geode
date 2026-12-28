"""Python importing a Geode module through the import hook (D3.2)."""

import os
import sys

import geode  # noqa: F401 - installs the import hook (D17.4)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import geometry  # ty: ignore[import-not-found]

v = geometry.Vector(x=6.0, y=8.0)
print(v.length())
print(geometry.add(v, geometry.Vector(x=1.0, y=1.0)))
print(geometry.Vector.__annotations__)

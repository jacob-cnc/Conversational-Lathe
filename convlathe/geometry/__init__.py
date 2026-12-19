"""Analytic turning geometry in the (z, r) section plane.

Coordinates are (z, r): axial position and physical radius, in mm. The plane
is drawn with z to the right and r up; counter-clockwise in this frame is G3
in LinuxCNC's G18 plane (see entities.Arc).
"""

from .entities import Line, Arc, Seg, Chain, Pt  # noqa: F401

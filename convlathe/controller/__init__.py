"""Controller-side services (architecture "Controller", matrix M10 and M12).

Stdlib-only and Qt-free so the lathe GUI (Industry-CAM-Engine) can import
them on the controller host, and so the P2 mock and tests can run them
offline. Nothing here needs CAM metadata in the program: both checks work on
any NGC file, handwritten or generated.

* ``readiness.check_readiness``: which tools the executable program actually
  requires from a start or restart line, and whether any required offset is
  known to be undefined (M10).
* ``spindle.precheck`` and ``spindle.diagnose``: measured-RPM checks before
  synchronized motion and operator messages for synchronization faults (M12).
"""

from .readiness import Readiness, check_readiness, required_tools  # noqa: F401
from .spindle import Diagnosis, SyncSegment, diagnose, precheck, sync_segments  # noqa: F401

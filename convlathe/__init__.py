"""Conversational Lathe: headless core plus optional PyQt5 desktop.

The core (everything outside ``convlathe.gui``) imports only the standard
library, so a saved job can be inspected, planned and posted without Qt,
HAL, a display server or LinuxCNC (architecture A2).
"""

__version__ = "0.3.0.dev0"
SCHEMA_VERSION = 1

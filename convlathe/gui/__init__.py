"""PyQt5 desktop workspace (workstream W4).

Everything Qt lives here. The workspace is a client of the headless core and
talks to it only through :mod:`convlathe.gui.api`, which guards the services
that other workstreams are still building so the window opens (and says "not
available") before they merge. ``quick`` and ``schema`` import no Qt and can be
used and tested headless.
"""

"""Is a tool on the GUI thread currently letting Qt run other events? (audit 2026-12-10, AUD-30 and AUD-31.)

Why this exists: a tool that loops on the GUI thread hands control back to Qt every ~50 ms (_chunked.py), and a tool that waits for a
QGIS task runs a nested QEventLoop (_background_processing.py). Both are needed: the window repaints and the Stop button is heard. But
the same event processing also delivers *queued cross-thread calls*: an MCP client's request (ToolDispatcher.request_callable) or a
chat turn's next tool (ToolDispatcher.request_execution) would then start in the MIDDLE of the running tool, on the same thread, against
the same layers. ToolDispatcher asks `busy()` and refuses such a call with a retryable error instead of running it nested.

Only the GUI thread changes or reads the counter (every caller is on it: the pumps run only there, and ToolDispatcher's slots run there),
so it needs no lock. Leaf module: imports nothing from the plugin."""
import contextlib

_state = {"depth": 0}

BUSY_MESSAGE = ("QGIS is in the middle of another tool (from the chat or from an MCP client). Nothing was run: try this call again when "
                "that tool has finished.")


def busy():
    """True while a GUI-thread tool is processing events (a slice pump or a nested event loop)."""
    return _state["depth"] > 0


@contextlib.contextmanager
def nested():
    """Marks the block as 'a tool is letting Qt run other events'. Call only on the GUI thread."""
    _state["depth"] += 1
    try:
        yield
    finally:
        _state["depth"] -= 1


def busy_result():
    """The refusal a nested call gets. A dict, like every tool result, with `retryable` so a client can tell it from a real failure."""
    return {"error": BUSY_MESSAGE, "status": "BUSY", "retryable": True}

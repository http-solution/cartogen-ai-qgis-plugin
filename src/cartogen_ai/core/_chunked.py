"""Cooperative chunking for loops that must run on QGIS's GUI thread.

Why (2026-10-12 processing-cost audit, docs/PROCESSING_COST_AUDIT_2026-10-12.md): tools run on the GUI thread, and `processEvents` was
called nowhere, so any loop over features, pairs or pixels froze QGIS for as long as it ran ("Not Responding", no Stop). The loops touch
QgsVectorLayer/QgsFeature objects, which are only safe on the GUI thread, so they cannot be moved to a worker (that is what
_background_processing.run_callable is for, and it is only valid for work with no QGIS objects). The remedy for those loops is to
SPLIT THE WORK INTO SMALL SLICES: after every slice of about 50 ms the loop hands control back to Qt (the window repaints, Stop is
heard), checks whether the user pressed Stop, and now and then reports progress.

    for feat in features(layer, "Classifying facilities"):      # a drop-in for layer.getFeatures()
        ...
    for pair in chunked(pairs, "Scoring pairs", total=n):      # any iterable
        ...
    y = Yielder("Matrix rows", total=n)                          # or tick by hand where a loop is awkward to wrap
    ... y.tick() ...

Pressing Stop raises _background_processing.AnalysisCancelledError, which every tool already lets through to the dispatcher. Off the
GUI thread (a worker, tests) nothing is pumped: the loop just runs. Pure Python apart from the optional Qt import; the clock, the pump,
the cancel check and the progress report are all injectable, which is how the offline tests exercise it."""
import contextlib
import time

from . import cancel_signal, reentry
from ._background_processing import AnalysisCancelledError, QGIS_AVAILABLE, _on_gui_thread
from .logger import log_event

if QGIS_AVAILABLE:
    from qgis.PyQt.QtCore import QCoreApplication

SLICE_SECONDS = 0.05          # how long a loop may run before it hands control back to Qt
REPORT_SECONDS = 3.0          # how often progress is announced
CHECK_EVERY = 64              # items between clock reads: a monotonic() call per feature would itself cost


def _default_pump():
    if QGIS_AVAILABLE and _on_gui_thread():
        with reentry.nested():          # AUD-30: a queued MCP or chat call delivered by this pump is refused, not run mid-loop (reentry.py)
            QCoreApplication.processEvents()


class Yielder:
    """Counts work items and, once per slice, pumps Qt, honours Stop and reports progress. One per loop; cheap to call."""

    def __init__(self, label="Working", total=None, slice_s=SLICE_SECONDS, report_s=REPORT_SECONDS, check_every=CHECK_EVERY,
                 clock=time.monotonic, pump=None, cancelled=None, report=None):
        self.label = label
        self.total = total
        self.count = 0
        self.pumps = 0
        self._slice, self._report_every, self._check_every = slice_s, report_s, max(1, int(check_every))
        self._clock = clock
        self._pump = _default_pump if pump is None else pump
        self._cancelled = cancel_signal.is_cancelled if cancelled is None else cancelled
        self._report = cancel_signal.report if report is None else report
        now = clock()
        self._last_pump = now
        self._last_report = now
        self._started = now

    def tick(self, n=1):
        """Call once per work item (or per `n` items). Raises AnalysisCancelledError when the user pressed Stop."""
        before = self.count
        self.count += n
        if self.count // self._check_every == before // self._check_every:
            return
        now = self._clock()
        if now - self._last_pump < self._slice:
            return
        self._last_pump = now
        self.pumps += 1
        self._pump()
        if self._cancelled():
            raise AnalysisCancelledError(f"{self.label}: stopped by the user after {self.count:,} items.")
        if now - self._last_report >= self._report_every:
            self._last_report = now
            of = f" of {self.total:,}" if self.total else ""
            self._report(f"{self.label}: {self.count:,}{of} done, {now - self._started:.0f}s (press Stop to cancel)")


def chunked(iterable, label="Working", total=None, **kwargs):
    """Yield the items of `iterable`, giving Qt a turn between slices of work (see the module docstring)."""
    y = Yielder(label, total=total, **kwargs)
    for item in iterable:
        y.tick()
        yield item


class LayerRemovedError(AnalysisCancelledError):
    """The layer a tool was reading was removed from the project (or deleted) while the tool gave Qt a turn. A subclass of the Stop
    error, so every tool already lets it through to the dispatcher, which reports it instead of carrying on with a half-read layer."""


def features(layer, label="Working", request=None, **kwargs):
    """A drop-in for `layer.getFeatures()` (or `layer.getFeatures(request)`) that keeps QGIS responsive and honours Stop.

    Audit 2026-12-10 (AUD-30): the pump between slices also processes the person's clicks, so the layer can be removed from the Layers
    panel in the middle of the loop. The layer's willBeDeleted signal is watched for the length of the loop; once it fires, the next
    slice raises LayerRemovedError with the layer's name instead of reading on (the result would be built from part of a layer that no
    longer exists, and any later call on the deleted object fails with a bare RuntimeError)."""
    try:
        total = int(layer.featureCount())
    except Exception as _exc:
        log_event("swallowed_exception", tag="Tools", tool="features", error_class=type(_exc).__name__, error=True)
        total = None
    try:
        name = str(layer.name())
    except Exception as _exc:
        log_event("swallowed_exception", tag="Tools", tool="features_name", error_class=type(_exc).__name__, error=True)
        name = "the layer"
    iterator = layer.getFeatures(request) if request is not None else layer.getFeatures()
    return _watched(iterator, layer, name, label, total, kwargs)


def _watched(iterator, layer, name, label, total, kwargs):
    removed = []
    signal = getattr(layer, "willBeDeleted", None)

    def on_removed():
        removed.append(True)
    connected = False
    if signal is not None and hasattr(signal, "connect"):
        try:
            signal.connect(on_removed)
            connected = True
        except Exception as exc:
            log_event("swallowed_exception", tag="Tools", tool="features_watch", error_class=type(exc).__name__, error=True)
    user_cancelled = kwargs.pop("cancelled", None) or cancel_signal.is_cancelled

    def cancelled():
        if removed:
            raise LayerRemovedError(f"{label}: the layer '{name}' was removed from the project while it was being read. Nothing was "
                                    "finished; load the layer again and repeat the request.")
        return user_cancelled()
    try:
        yield from chunked(iterator, label, total=total, cancelled=cancelled, **kwargs)
    finally:
        # Not once willBeDeleted has fired: QGIS emits it from the layer's destructor, so the C++ object is gone and disconnect() on its
        # signal is a segfault that contextlib.suppress cannot catch (found 2026-12-10 by the rc13 test audit: field_statistics on a
        # 2,000,000-point layer removed mid-read crashed real QGIS 4.2.2 at this line, GUI and headless). The connection dies with the object.
        if connected and not removed:
            with contextlib.suppress(Exception):
                signal.disconnect(on_removed)


def ensure_within(count, limit, what, advice="Clip or filter the input first."):
    """Raise ValueError with a plain message when `count` (a number of items, pairs or values) is over `limit`. Pure.

    The one place a tool states a work budget, so the wording is the same everywhere and a refusal says what to do."""
    if count > limit:
        raise ValueError(f"{what} is {count:,}, above the {limit:,} this tool will attempt. {advice}")

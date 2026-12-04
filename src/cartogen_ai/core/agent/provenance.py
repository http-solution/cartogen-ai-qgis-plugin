"""
Deterministic Provenance Record for Cartogen AI -- point 17 of
docs/QGIS_PRODUCTION_ARCHITECTURE_REVIEW_2026-09-04.md.

That entry flagged a REAL GAP: no JSON provenance/processing-log writer
exists anywhere in this codebase. The closest thing,
`export_tools.py`'s `_layer_provenance_entries`, only ever builds a
human-readable *text* section for a Word/Markdown report -- there was
nothing machine-readable, and nothing that folded in QA results.

Per that entry's own suggestion, this module does NOT track lineage or
QA-gate status a second time -- it reads both off the two records that
already exist and are already tracked per-layer as JSON custom
properties: `lineage.py`'s tool-execution history (the algorithm-chain
half) and `dataset_status.py`'s status/history/checks record (the
QA-results half, point 2). This module is purely the assembly step:
build_provenance_record(layer) reads both, adds the QGIS version the
record was generated under, and returns one combined dict. Writing that
dict to an actual sidecar *file* on disk is a separate, side-effecting
step deliberately left to agent/tools/provenance_tools.py's
write_provenance_sidecar -- this module stays pure computation, duck-typed
on layer.name()/customProperty() the same way lineage.py and
dataset_status.py already are, so it's directly unit-testable without a
live QGIS install (see tests/test_provenance.py).
"""

import time
from ..logger import log_event

try:
    from qgis.core import Qgis
    QGIS_AVAILABLE = True
except ImportError:
    QGIS_AVAILABLE = False


def _qgis_version():
    """Returns the running QGIS version string (e.g. "3.34.5-Prizren"), or
    None when QGIS isn't available/importable -- never guessed."""
    if not QGIS_AVAILABLE:
        return None
    try:
        return Qgis.QGIS_VERSION
    except Exception as _exc:
        log_event("swallowed_exception", tag="Tools", tool="_qgis_version", error_class=type(_exc).__name__, error=True)
        return None


CHECKS_PROPERTY_KEY = "cartogen/checks"      # same key as result_gate.CHECKS_PROPERTY_KEY (a test pins it); not imported so this module needs no QGIS


def _stored_result_checks(layer):
    """The automatic result checks the result gate stored on the layer (latest runs, oldest first); [] when none or the property is damaged. Pure."""
    import json
    try:
        runs = json.loads(layer.customProperty(CHECKS_PROPERTY_KEY, "[]") or "[]")
    except Exception as _exc:
        log_event("swallowed_exception", tag="Tools", tool="_stored_result_checks", error_class=type(_exc).__name__, error=True)
        return []
    return [r for r in runs if isinstance(r, dict)] if isinstance(runs, list) else []


def build_provenance_record(layer, lookup=None) -> dict:
    """Builds a machine-readable provenance record for a layer:

        {
            "layer_name": <str>,
            "generated_at": "<local timestamp>",
            "qgis_version": <str or None>,
            "lineage": [...],     # lineage.py's get_layer_lineage(layer)
            "qa_status": {...},   # dataset_status.py's get_dataset_status(layer): the MANUAL lifecycle gate, empty unless the status tools were used
            "result_checks": [...],   # the AUTOMATIC checks the result gate stored on the layer after each analysis (a different record from qa_status)
            "sources": [...],     # source_record.py: where fetched data came from (own + inherited through lineage when `lookup(name)` is given)
        }

    Pure computation, no file I/O. Duck-typed on layer.name() plus
    whatever lineage.py/dataset_status.py themselves require
    (customProperty) -- a layer object missing name() entirely is
    rejected outright rather than producing a record with a guessed or
    missing identity."""
    if layer is None or not hasattr(layer, "name"):
        return {"error": "build_provenance_record requires a QGIS layer object."}

    from .lineage import get_layer_lineage
    from ..models.dataset_status import get_dataset_status
    from ...infrastructure.settings_keys import PROJECT_PROPERTY_ANALYSIS_ID
    from ..logger import log_event
    from . import source_record

    analysis_id = None
    try:
        analysis_id = layer.customProperty(PROJECT_PROPERTY_ANALYSIS_ID, None)
    except Exception as e:
        log_event("analysis_id_read_failed", tag="provenance",
                  error_class=type(e).__name__, error=True)
        analysis_id = None

    record = {
        "layer_name": layer.name(),
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "qgis_version": _qgis_version(),
        "lineage": get_layer_lineage(layer),
        "qa_status": get_dataset_status(layer),
        "result_checks": _stored_result_checks(layer),
        "sources": source_record.collect(layer, lookup),
    }
    if analysis_id:
        record["analysis_id"] = analysis_id
    return record

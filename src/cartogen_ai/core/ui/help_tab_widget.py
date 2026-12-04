"""Help tab, extracted from dock_widget.py's CartogenAiDockWidget
(docs/archive/DOCK_WIDGET_SPLIT_PLAN_2026-08-21.md). No live state -- lowest-risk of the
three tabs to split out, per that plan's step 4. The text itself lives in help_content.py (Qt-free, testable)."""

from qgis.PyQt.QtWidgets import QWidget, QVBoxLayout, QTextBrowser

from .help_content import build_help_html as _build_help_html
from ..logger import log_event


class HelpTabWidget(QWidget):
    def __init__(self, parent=None, version=None):
        super().__init__(parent)
        help_layout = QVBoxLayout(self)
        help_layout.setContentsMargins(4, 4, 4, 4)
        help_browser = QTextBrowser()
        help_browser.setOpenExternalLinks(True)
        try:
            from .. import environment
            environment_line = environment.describe(environment.detect())
        except Exception as _exc:
            log_event("swallowed_exception", tag="Tools", tool="__init__", error_class=type(_exc).__name__, error=True)
            environment_line = None                            # the Help must open even if the machine cannot be described
        help_browser.setHtml(_build_help_html(version=version, environment_line=environment_line))
        help_layout.addWidget(help_browser)

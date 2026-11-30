"""Does the text of a report layout fit its box? Measures the BODY_TEXT label of every report template in a real QGIS (written 2026-11-30 after the rc9 Windows run, rows C20 and C25, where the
METHOD AND LIMITS / NOTE text ran past its box). It prints needed height / box height per orientation; above 1.0 the text is cut off or runs over the footer. Run it in the CI QGIS image:
docker run --rm -e QT_QPA_PLATFORM=offscreen -v "$PWD":/repo:ro qgis/qgis@<digest> sh -c 'export PYTHONPATH=$PYTHONPATH:/repo:/repo/src; python3 /repo/tests/manual_live_checks/bulletin_fit_real_qgis.py'
Prints only; asserts nothing. Not a unit test (tests/test_layout_report_kinds_live.py pins the fix)."""
# ruff: noqa: E402
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, ROOT)
from qgis.core import QgsApplication, QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer

app = QgsApplication([b"fit"], True)
QgsApplication.setPrefixPath("/usr", True)
app.initQgis()
layer = QgsVectorLayer("Polygon?crs=EPSG:4326&field=name:string&field=cases:integer&field=rate:double", "smoke_districts_cases", "memory")
feats = []
for i in range(9):
    f = QgsFeature(layer.fields())
    x = 44.0 + i * 0.1
    f.setGeometry(QgsGeometry.fromWkt(f"POLYGON(({x} 15, {x + 0.09} 15, {x + 0.09} 15.09, {x} 15.09, {x} 15))"))
    f.setAttributes([f"D{i + 1}", 10 + i * 7, 20.5 + i])
    feats.append(f)
layer.dataProvider().addFeatures(feats)
layer.updateExtents()
QgsProject.instance().addMapLayer(layer)
from cartogen_ai.core.agent.tools.layout_tools import create_print_layout

BODY = ("Cases of the notifiable disease reported to the surveillance system up to 2026-11-08 across nine districts. The highest crude rate is in the north-east, "
        "where one statistically significant cluster was found by the spatial scan; the south shows lower rates and several suppressed small numbers.")
FIG = [{"label": "Total cases", "value": "707"}, {"label": "Highest district", "value": "D9: 66"}, {"label": "Cluster cases", "value": "135"}, {"label": "Areas in cluster", "value": "9"}]
SRC = ["Ministry of Health weekly notifications 2026-W44", "WorldPop 2020 population"]
for template in ("epi_bulletin", "field_report", "change_report", "sitrep"):
    for orientation in ("portrait", "landscape"):
        r = create_print_layout("Bulletin", template=template, page_orientation=orientation, body_text=BODY, key_figures=FIG[:3] if template != "epi_bulletin" else FIG, sources=SRC)
        if not r.get("success"):
            print(template, orientation, "ERROR", str(r)[:200])
            continue
        lay = QgsProject.instance().layoutManager().layoutByName(r["layout_name"])
        lab, foot = lay.itemById("BODY_TEXT"), lay.itemById("FOOTER")
        from cartogen_ai.core.agent.tools import layout_style
        fmt = lab.textFormat()
        need_mm = layout_style.body_label_needed_mm(lab, lab.text())
        box = lab.rect().height()
        gap = foot.pos().y() - (lab.pos().y() + need_mm)
        print(f"{template:14s} {orientation:9s} font {fmt.size():.0f}pt  box {box:5.1f} mm  needs {need_mm:5.1f} mm  ratio {need_mm / box:4.2f}  clear of footer by {gap:5.1f} mm  chars {len(lab.text())}")

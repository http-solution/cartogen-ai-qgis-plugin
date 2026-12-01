# ruff: noqa
"""Writes out/render2.pkl for render_sheets_v2.py: classes and HAND from both elevation models, scored with the Copernicus breaks. Needs audit_tests.py in the same folder (it execs the part before "out = {}")."""
import os, sys, pickle
src = open("/case/audit.py").read().split("out = {}")[0]
exec(src)
P1, P2 = pipeline(cop), pipeline(srtm); base = P1["basin"]
i1, _ = index(P1); i2, _ = index(P2); br = nb(i1[base])
c1 = np.digitize(i1, br); c2 = np.digitize(i2, br)            # SRTM scored with the Copernicus breaks so the classes are comparable
pickle.dump({"breaks": br, "cls_cop": c1, "cls_srtm": c2, "hand_cop": P1["hand"], "hand_srtm": P2["hand"], "basin": base}, open("out/render2.pkl", "wb"))
print("breaks", [round(b, 2) for b in br], "ok")

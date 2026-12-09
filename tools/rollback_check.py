"""Rollback check (audit 2026-12-09, AUD-19, PLAN-077 step 5): install a NEWER plugin zip, use it, put the PREVIOUS zip over it, and see what survives.

docs/RELEASE_PLAN.md says rollback is "disable the plugin, install the previous zip over it, restart QGIS" and that settings and project data are kept, but that was never
tested. This runs inside a QGIS Python (the CI live image) with a throw-away profile (QGIS_CUSTOM_CONFIG_PATH), in three separate processes like three QGIS sessions:
  1. NEW zip installed; the plugin is started; a setting is written; a layer is tagged through the plugin's own sensitivity tool; a project is saved; the plugin is unloaded.
  2. OLD zip extracted OVER the same folder (files of the new version that the old one lacks stay, as when QGIS installs a zip over a folder).
  3. The plugin is started again; the setting, the project, the layer's tag and the plugin's own version are read back.
Usage (inside the QGIS image):  python3 tools/rollback_check.py --new NEW.zip --old OLD.zip
Prints one line per check and exits 1 if any fails. It proves the files and stored data survive a downgrade; it does not prove the old version's UI works (a person does that)."""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import zipfile

PLUGIN_DIR_NAME = "cartogen_ai_plugin"
SETTING_KEY = "cartogen_ai/rollback_probe"
LAYER = "rollback_probe_points"
_APP = []     # the application object must stay referenced or Qt destroys it


def _extract(zip_path, plugins_dir):
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(plugins_dir)


def _boot(profile):
    os.environ["QGIS_CUSTOM_CONFIG_PATH"] = profile
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from qgis.core import QgsApplication
    app = QgsApplication([b"rollbackcheck"], True)
    QgsApplication.setPrefixPath("/usr", True)
    app.initQgis()
    _APP.append(app)
    return app


def _start_plugin(plugins_dir):
    sys.path.insert(0, plugins_dir)
    from qgis.PyQt.QtWidgets import QMainWindow
    from tests.test_plugin_main_live import _FakeIface
    import importlib
    module = importlib.import_module(PLUGIN_DIR_NAME)
    window = QMainWindow()
    plugin = module.classFactory(_FakeIface(window))
    plugin.initGui()
    return plugin, window


def _layer_tag(project_path):
    from qgis.core import QgsProject
    project = QgsProject()
    if not project.read(project_path):
        return {"error": "project did not open"}
    layers = project.mapLayersByName(LAYER)
    if len(layers) != 1:
        return {"error": f"expected one layer '{LAYER}', found {len(layers)}"}
    layer = layers[0]
    raw = {k: str(layer.customProperty(k)) for k in layer.customPropertyKeys() if "sensitiv" in k.lower() or "cartogen" in k.lower()}
    return {"valid": layer.isValid(), "features": layer.featureCount(), "raw_properties": raw}


def phase_write(plugins_dir, profile, work):
    _boot(profile)
    plugin, _window = _start_plugin(plugins_dir)
    from qgis.core import QgsProject, QgsSettings, QgsVectorLayer
    QgsSettings().setValue(SETTING_KEY, "kept")
    path = os.path.join(work, "probe.geojson")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"n": i}, "geometry": {"type": "Point", "coordinates": [30 + i, 10 + i]}} for i in range(5)]}, f)
    layer = QgsVectorLayer(path, LAYER, "ogr")
    project = QgsProject.instance()
    project.addMapLayer(layer)
    from cartogen_ai.core.agent.tools.sensitivity_tools import set_layer_sensitivity
    result = set_layer_sensitivity(LAYER, "RESTRICTED", "rollback probe", confirmed=True)
    if not result.get("success"):
        raise SystemExit(f"could not tag the probe layer: {result}")
    project_path = os.path.join(work, "probe.qgz")
    if not project.write(project_path):
        raise SystemExit("could not save the probe project")
    state = {"version": _metadata_version(plugins_dir), "project_layer": _layer_tag(project_path)}
    plugin.unload()
    print("STATE " + json.dumps(state))


def _metadata_version(plugins_dir):
    with open(os.path.join(plugins_dir, PLUGIN_DIR_NAME, "metadata.txt"), encoding="utf-8") as f:
        for line in f:
            if line.startswith("version="):
                return line.split("=", 1)[1].strip()
    return None


def phase_read(plugins_dir, profile, work):
    _boot(profile)
    plugin, _window = _start_plugin(plugins_dir)
    from qgis.core import QgsProject, QgsSettings
    project_path = os.path.join(work, "probe.qgz")
    project = QgsProject.instance()
    opened = project.read(project_path)
    level = None
    try:
        from cartogen_ai.core.agent.tools.sensitivity_tools import get_layer_sensitivity
        level = get_layer_sensitivity(LAYER).get("level")
    except Exception as exc:   # the old version may not have the tool: report, do not hide
        level = f"unreadable: {type(exc).__name__}: {exc}"
    state = {"version": _metadata_version(plugins_dir), "setting": QgsSettings().value(SETTING_KEY), "project_opened": bool(opened),
             "layer_tag_via_old_plugin": level, "project_layer": _layer_tag(project_path), "plugin_started": True}
    plugin.unload()
    print("STATE " + json.dumps(state))


def _run_phase(args, phase, plugins_dir, profile, work):
    command = [sys.executable, os.path.abspath(__file__), "--phase", phase, "--plugins", plugins_dir, "--profile", profile, "--work", work]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [os.getcwd(), os.environ.get("PYTHONPATH", "")])))
    out = subprocess.run(command, capture_output=True, text=True, timeout=300, check=False, env=env)  # noqa: S603 -- our own interpreter and script
    lines = [line for line in out.stdout.splitlines() if line.startswith("STATE ")]
    if not lines:
        print(out.stdout[-2000:])
        print(out.stderr[-2000:])
        raise SystemExit(f"phase {phase} produced no state (exit {out.returncode})")
    return json.loads(lines[-1][6:])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--new")
    parser.add_argument("--old")
    parser.add_argument("--phase")
    parser.add_argument("--plugins")
    parser.add_argument("--profile")
    parser.add_argument("--work")
    args = parser.parse_args()
    if args.phase == "write":
        return phase_write(args.plugins, args.profile, args.work)
    if args.phase == "read":
        return phase_read(args.plugins, args.profile, args.work)
    root = tempfile.mkdtemp(prefix="rollback_check_")
    plugins, profile, work = (os.path.join(root, n) for n in ("plugins", "profile", "work"))
    for d in (plugins, profile, work):
        os.makedirs(d)
    _extract(args.new, plugins)
    before = _run_phase(args, "write", plugins, profile, work)
    _extract(args.old, plugins)          # OVER the same folder, like an install from zip
    after = _run_phase(args, "read", plugins, profile, work)
    checks = [
        ("the old version's files are in place", after["version"] != before["version"], f"{before['version']} -> {after['version']}"),
        ("the plugin starts after the downgrade", after.get("plugin_started") is True, ""),
        ("the setting written by the newer version is still there", after["setting"] == "kept", repr(after["setting"])),
        ("the project saved by the newer version opens", after["project_opened"], ""),
        ("the layer is intact", after["project_layer"].get("valid") is True and after["project_layer"].get("features") == 5, str(after["project_layer"])[:120]),
        ("the sensitivity tag survives in the project file", after["project_layer"].get("raw_properties") == before["project_layer"].get("raw_properties") and bool(before["project_layer"].get("raw_properties")), str(after["project_layer"].get("raw_properties"))[:160]),
        ("the old plugin reads the tag the new one wrote", after["layer_tag_via_old_plugin"] == "RESTRICTED", repr(after["layer_tag_via_old_plugin"])),
    ]
    failed = 0
    for name, ok, note in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {note}")
        failed += 0 if ok else 1
    print(f"{len(checks) - failed} of {len(checks)} checks pass ({before['version']} then {after['version']} over it)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

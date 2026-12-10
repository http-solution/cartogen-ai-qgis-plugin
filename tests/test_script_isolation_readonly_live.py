"""Live-QGIS test for audit A06: the isolated script's scratch project holds COPIES of file-backed layers, so editing them cannot
change the user's files. Simulates the worker by editing the scratch project directly. Written without hand-testing; the Docker
QGIS run is the only execution evidence."""
import os
import shutil
import tempfile
import unittest

try:
    from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsVectorFileWriter, QgsVectorLayer, QgsCoordinateTransformContext
    QGIS_LIVE_AVAILABLE = True
except ImportError:
    QGIS_LIVE_AVAILABLE = False


def _boot_qgis():
    from tests.test_chat_widget_live import _boot_qgis as _shared_boot
    return _shared_boot()


class TestLocalFilePath(unittest.TestCase):
    def test_non_files_are_not_copied(self):
        from cartogen_ai.core.agent.services.script_isolation import local_file_path
        for source in ("", None, "dbname='x' table=\"t\"", "/vsicurl/http://a/b.tif", "https://a/b.gpkg", "PG:dbname=x"):
            self.assertIsNone(local_file_path(source))

    def test_a_real_file_with_layername_suffix_resolves(self):
        from cartogen_ai.core.agent.services.script_isolation import local_file_path
        handle, path = tempfile.mkstemp(suffix=".gpkg")
        os.close(handle)
        self.addCleanup(os.remove, path)
        self.assertEqual(local_file_path(path + "|layername=roads"), path)


class TestDetachUncopyableLayers(unittest.TestCase):
    """AUD-26 (BUG-2026-12-10-4), replacing #220's read-only lock: setReadOnly(True) did not stop a script writing through the data
    provider, so a layer with no file to copy is handed over as a GeoPackage copy, or left out when it is too large or cannot be copied.
    Pure, with fakes."""

    class _Layer:
        def __init__(self, name, count=10, provider="postgres", vector=True):
            self._name, self._count, self._provider = name, count, provider
            self.source_now = None
            if vector:
                self.getFeatures = lambda *a: iter(())

        def name(self):
            return self._name

        def providerType(self):
            return self._provider

        def featureCount(self):
            if isinstance(self._count, Exception):
                raise self._count
            return self._count

        def setDataSource(self, path, name, provider):
            self.source_now = (path, provider)

    class _Project:
        def __init__(self, layers):
            self.layers = dict(layers)

        def mapLayers(self):
            return dict(self.layers)

        def mapLayer(self, layer_id):
            return self.layers.get(layer_id)

        def removeMapLayer(self, layer_id):
            self.layers.pop(layer_id, None)

    def _run(self, layers, handled=(), export_ok=True):
        from unittest.mock import patch
        from cartogen_ai.core.agent.services import script_isolation as si
        scratch = self._Project(layers)
        with patch.object(si, "_export_ok", return_value=export_ok):
            left_out = si._detach_uncopyable_layers(scratch, self._Project({}), tempfile.gettempdir(), set(handled))
        return scratch, left_out

    def test_a_small_database_layer_is_handed_over_as_a_copy(self):
        db = self._Layer("roads_pg", count=100)
        scratch, left_out = self._run({"db": db})
        self.assertEqual(left_out, [])
        self.assertEqual(db.source_now[1], "ogr")
        self.assertTrue(db.source_now[0].endswith(".gpkg"))
        self.assertIn("db", scratch.layers)

    def test_a_large_database_layer_is_left_out_and_named(self):
        from cartogen_ai.core.agent.services import script_isolation as si
        scratch, left_out = self._run({"big": self._Layer("parcels", count=si.MAX_SNAPSHOT_FEATURES + 1)})
        self.assertEqual(left_out, ["parcels"])
        self.assertNotIn("big", scratch.layers)

    def test_a_layer_whose_copy_fails_or_count_is_unknown_is_left_out(self):
        scratch, left_out = self._run({"a": self._Layer("a"), "b": self._Layer("b", count=RuntimeError("down"))}, export_ok=False)
        self.assertEqual(sorted(left_out), ["a", "b"])
        self.assertEqual(scratch.layers, {})

    def test_handled_and_non_vector_layers_are_untouched(self):
        copied, wms = self._Layer("copied"), self._Layer("basemap", provider="wms", vector=False)
        scratch, left_out = self._run({"copied": copied, "wms": wms}, handled={"copied"})
        self.assertEqual((left_out, copied.source_now, wms.source_now), ([], None, None))
        self.assertEqual(set(scratch.layers), {"copied", "wms"})

    def test_the_reply_names_a_withheld_layer(self):
        from cartogen_ai.core.agent.services.script_isolation import with_withheld_note
        reply = with_withheld_note({"success": True, "result": 3}, ["parcels"])
        self.assertEqual(reply["withheld_layers"], ["parcels"])
        self.assertIn("parcels", reply["withheld_note"])
        self.assertEqual(with_withheld_note({"success": True}, []), {"success": True})


@unittest.skipUnless(QGIS_LIVE_AVAILABLE, "requires real QGIS")
class TestScratchProjectIsReadOnlyCopy(unittest.TestCase):
    def setUp(self):
        _boot_qgis()
        QgsProject.instance().clear()
        self.addCleanup(QgsProject.instance().clear)
        self.tempdir = tempfile.mkdtemp(prefix="cartogen_ro_test_")
        self.addCleanup(shutil.rmtree, self.tempdir, True)

    def test_deleting_features_in_the_scratch_copy_leaves_the_users_file_alone(self):
        from cartogen_ai.core.agent.services import script_isolation as si
        mem = QgsVectorLayer("Point?crs=EPSG:4326&field=id:integer", "src", "memory")
        feats = []
        for i in range(3):
            f = QgsFeature(mem.fields())
            f.setGeometry(QgsGeometry.fromWkt(f"POINT({i} {i})"))
            f.setAttributes([i])
            feats.append(f)
        mem.dataProvider().addFeatures(feats)
        user_file = os.path.join(self.tempdir, "user_data.gpkg")
        options = QgsVectorFileWriter.SaveVectorOptions()
        options.driverName = "GPKG"
        QgsVectorFileWriter.writeAsVectorFormatV3(mem, user_file, QgsCoordinateTransformContext(), options)
        live = QgsVectorLayer(user_file, "user_data", "ogr")
        self.assertTrue(live.isValid())
        QgsProject.instance().addMapLayer(live)

        work = tempfile.mkdtemp(prefix="cartogen_ro_work_")
        self.addCleanup(shutil.rmtree, work, True)
        scratch_path, _memory_ids = si._build_scratch_project(work)
        scratch = QgsProject()
        scratch.read(scratch_path)
        layer = scratch.mapLayersByName("user_data")[0]
        self.assertNotEqual(os.path.normcase(layer.source().split("|")[0]), os.path.normcase(user_file))
        self.assertTrue(layer.startEditing())
        layer.deleteFeatures([f.id() for f in layer.getFeatures()])
        self.assertTrue(layer.commitChanges())

        reopened = QgsVectorLayer(user_file, "check", "ogr")
        self.assertEqual(reopened.featureCount(), 3)

    def test_a_layer_with_no_file_to_copy_is_handed_over_as_a_copy_the_script_cannot_write_through(self):
        """#220, then AUD-26: a /vsimem/ source stands in for a database layer (an OGR layer that local_file_path does not treat as a file).
        It used to be locked read-only, which a provider-level delete ignored; now the scratch project holds a GeoPackage copy, and a
        delete through the copy's data provider leaves the original untouched. The snapshot file naming the original source is gone."""
        from osgeo import gdal
        from cartogen_ai.core.agent.services import script_isolation as si
        name = "/vsimem/cartogen_no_copy.geojson"
        gdal.FileFromMemBuffer(name, b'{"type":"FeatureCollection","features":[{"type":"Feature","properties":{"id":1},'
                                     b'"geometry":{"type":"Point","coordinates":[1,1]}}]}')
        self.addCleanup(gdal.Unlink, name)
        live = QgsVectorLayer(name, "no_copy", "ogr")
        self.assertTrue(live.isValid())
        QgsProject.instance().addMapLayer(live)
        work = tempfile.mkdtemp(prefix="cartogen_ro_work_")
        self.addCleanup(shutil.rmtree, work, True)
        scratch_path, _ids = si._build_scratch_project(work)
        scratch = QgsProject()
        scratch.read(scratch_path)
        layer = scratch.mapLayersByName("no_copy")[0]
        self.assertNotIn("vsimem", layer.source())
        self.assertTrue(layer.dataProvider().deleteFeatures([f.id() for f in layer.getFeatures()]))
        original = QgsVectorLayer(name, "check", "ogr")
        self.assertEqual(original.featureCount(), 1)
        self.assertFalse(os.path.exists(os.path.join(work, "live_snapshot.qgz")))


if __name__ == "__main__":
    unittest.main()

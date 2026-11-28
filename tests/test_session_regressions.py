"""Offline regressions from live QGIS sessions: snapshot safety and single-symbol style."""

from importlib import import_module
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from qgis.core import QgsApplication, QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import QSettings

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
Config = import_module(f"{ROOT.name}.config").Config
QgisToolkit = import_module(f"{ROOT.name}.core.toolkit").QgisToolkit


class SessionRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QgsApplication.instance() or QgsApplication([], True)

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        settings = QSettings(str(self.temp / "session_regressions.ini"), QSettings.Format.IniFormat)
        self.config = Config()
        self.config._s = settings
        self.project = QgsProject.instance()
        self.project.clear()
        self.addCleanup(self.project.clear)
        self.toolkit = QgisToolkit(iface=None, config=self.config)
        self.addCleanup(self.toolkit.cleanup_agent_layers)

    def test_run_pyqgis_snapshot_preserves_project_filename_and_signals(self):
        layer = QgsVectorLayer("Point?crs=EPSG:4326&field=nome:string(40)", "Aldeias", "memory")
        self.assertTrue(layer.isValid())
        self.assertTrue(self.project.addMapLayer(layer))

        real_path = str(self.temp / "real_project.qgz")
        self.assertTrue(self.project.write(real_path))
        self.assertEqual(self.project.fileName(), real_path)

        write_signals = []
        self.project.writeProject.connect(lambda _doc: write_signals.append(True))

        first = self.toolkit.run_pyqgis("result = len(QgsProject.instance().mapLayers())")
        self.assertTrue(first["ok"], first)
        self.assertEqual(first["result"], 1)
        self.assertEqual(self.project.fileName(), real_path)
        self.assertEqual(write_signals, [])

        snap_path = self.toolkit._last_project_snapshot
        self.assertIsNotNone(snap_path)
        self.assertTrue(Path(snap_path).is_file())
        self.assertNotEqual(Path(snap_path).resolve(), Path(real_path).resolve())

        # Unchanged on-disk project reuses the existing snapshot without creating duplicates.
        second = self.toolkit.run_pyqgis("result = len(QgsProject.instance().mapLayers())")
        self.assertTrue(second["ok"], second)
        self.assertEqual(self.toolkit._last_project_snapshot, snap_path)

        saved = self.toolkit.save_project(confirm=True)
        self.assertTrue(saved["ok"], saved)
        self.assertEqual(saved["path"], real_path)
        self.assertEqual(self.project.fileName(), real_path)

        # Updating the project on disk refreshes the snapshot and unlinks the stale one.
        third = self.toolkit.run_pyqgis("result = len(QgsProject.instance().mapLayers())")
        self.assertTrue(third["ok"], third)
        new_snap_path = self.toolkit._last_project_snapshot
        self.assertIsNotNone(new_snap_path)
        self.assertNotEqual(new_snap_path, snap_path)
        self.assertFalse(Path(snap_path).exists())
        self.assertTrue(Path(new_snap_path).is_file())

        self.toolkit.cleanup_agent_layers()
        self.assertIsNone(self.toolkit._last_project_snapshot)
        self.assertFalse(Path(new_snap_path).exists())

    def test_set_layer_style_single_applies_color_and_color_ramp_and_rejects_invalid(self):
        layers = []
        for idx in range(3):
            lyr = QgsVectorLayer("Polygon?crs=EPSG:4326&field=nome:string(40)", f"TI_{idx}", "memory")
            self.assertTrue(lyr.isValid())
            self.assertTrue(self.project.addMapLayer(lyr))
            layers.append(lyr)

        res0 = self.toolkit.set_layer_style(layers[0].id(), "single", color="#7b3294", opacity=60)
        res1 = self.toolkit.set_layer_style(layers[1].id(), "single", color_ramp=["#e377c2"], opacity=60)
        res2 = self.toolkit.set_layer_style(layers[2].id(), "single", color_ramp=["#d62728"], opacity=120)

        self.assertTrue(res0["ok"], res0)
        self.assertTrue(res1["ok"], res1)
        self.assertTrue(res2["ok"], res2)
        self.assertEqual(res0["color"], "#7b3294")
        self.assertEqual(res1["color"], "#e377c2")
        self.assertEqual(res2["color"], "#d62728")

        self.assertEqual(layers[0].renderer().symbol().color().name(), "#7b3294")
        self.assertEqual(layers[1].renderer().symbol().color().name(), "#e377c2")
        self.assertEqual(layers[2].renderer().symbol().color().name(), "#d62728")
        self.assertAlmostEqual(layers[0].opacity(), 0.6, places=2)
        self.assertAlmostEqual(layers[1].opacity(), 0.6, places=2)
        self.assertAlmostEqual(layers[2].opacity(), 1.0, places=2)

        bad = self.toolkit.set_layer_style(layers[0].id(), "single", color="not-a-color")
        self.assertFalse(bad["ok"])
        self.assertIn("Invalid color", bad["error"])


if __name__ == "__main__":
    unittest.main()

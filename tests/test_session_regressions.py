"""Offline regressions from live QGIS sessions: project path/signal safety and single-symbol style."""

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

    def test_run_pyqgis_preserves_project_filename_dirty_state_and_signals(self):
        layer = QgsVectorLayer("Point?crs=EPSG:4326&field=nome:string(40)", "Aldeias", "memory")
        self.assertTrue(layer.isValid())
        self.assertTrue(self.project.addMapLayer(layer))

        real_path = str(self.temp / "real_project.qgz")
        self.assertTrue(self.project.write(real_path))
        self.assertEqual(self.project.fileName(), real_path)

        # Unsaved in-memory edit must survive run_pyqgis and land in real_path on save_project.
        unsaved = QgsVectorLayer("Point?crs=EPSG:4326&field=nome:string(40)", "Estruturas", "memory")
        self.assertTrue(unsaved.isValid())
        self.assertTrue(self.project.addMapLayer(unsaved))
        self.project.setTitle("Edited")
        self.project.setDirty(True)
        self.assertTrue(self.project.isDirty())

        write_signals = []
        self.project.writeProject.connect(lambda _doc: write_signals.append(True))

        res = self.toolkit.run_pyqgis("result = len(QgsProject.instance().mapLayers())")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["result"], 2)
        self.assertEqual(self.project.fileName(), real_path)
        self.assertTrue(self.project.isDirty())
        self.assertEqual(write_signals, [])

        saved = self.toolkit.save_project(confirm=True)
        self.assertTrue(saved["ok"], saved)
        self.assertEqual(saved["path"], real_path)
        self.assertEqual(self.project.fileName(), real_path)

        reloaded = QgsProject()
        self.assertTrue(reloaded.read(real_path))
        self.assertEqual(reloaded.title(), "Edited")
        self.assertEqual(sorted(lyr.name() for lyr in reloaded.mapLayers().values()), ["Aldeias", "Estruturas"])

    def test_set_layer_style_single_applies_color_and_rejects_invalid_inputs(self):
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

        bad_color = self.toolkit.set_layer_style(layers[0].id(), "single", color="not-a-color")
        self.assertFalse(bad_color["ok"])
        self.assertIn("Invalid color", bad_color["error"])

        for invalid_opacity in (float("nan"), float("inf"), 10**400, "abc"):
            bad_op = self.toolkit.set_layer_style(
                layers[0].id(), "single", color="#00ff00", opacity=invalid_opacity
            )
            self.assertFalse(bad_op["ok"])
            self.assertIn("Invalid opacity", bad_op["error"])
            self.assertEqual(layers[0].renderer().symbol().color().name(), "#7b3294")
            self.assertAlmostEqual(layers[0].opacity(), 0.6, places=2)


if __name__ == "__main__":
    unittest.main()

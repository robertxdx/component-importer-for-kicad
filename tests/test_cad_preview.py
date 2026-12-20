import json
import os
import unittest
from unittest.mock import Mock, patch

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from component_importer.cad_preview import Mesh, drawing, model_id
from component_importer.gui_cad_preview import PreviewCanvas, PreviewStrip


SVG = '<svg viewBox="0 0 80 50"><g layerid="1"><circle cx="40" cy="25" r="15"/></g></svg>'
OBJ = b"""newmtl red
Kd 1 0 0
newmtl blue
Kd 0 0 1
v -1 -1 1
v 1 -1 1
v 0 1 1
v -1 -1 0
v 1 -1 0
v 0 1 0
usemtl red
f 1/1 2/2 3/3
usemtl blue
f -3 -2 -1
"""


class PreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen"}):
            cls.app = QApplication.instance() or QApplication([])

    def test_depth_uses_front_face_on_both_sides(self):
        mesh = Mesh.parse(OBJ)
        front = mesh.render(0, 0, 96).pixelColor(48, 48)
        back = mesh.render(0, 180, 96).pixelColor(48, 48)
        self.assertGreater(front.red(), front.blue())
        self.assertGreater(back.blue(), back.red())
        with self.assertRaises(ValueError):
            Mesh.parse(b"v nan nan 1\nf 1 1 1")
        with self.assertRaises(ValueError):
            Mesh.parse(b"v 0 0 0\nf 1 2 3")

    def test_only_model_identifiers_are_accepted(self):
        def payload(value):
            shape = "SVGNODE~" + json.dumps({"attrs": {"uuid": value}})
            return json.dumps({"result": {"packageDetail": {"dataStr": {"shape": [shape]}}}}).encode()
        self.assertEqual(model_id(payload("abcd" * 8)), "abcd" * 8)
        self.assertEqual(model_id(payload("../wrong")), "")

    def test_drawing_and_model_availability_are_independent(self):
        strip = PreviewStrip()
        strip.set_drawings(json.dumps({"result": [
            {"docType": 2, "svg": SVG}, {"docType": "2", "svg": SVG},
            {"docType": 4, "svg": SVG}
        ]}).encode())
        strip.find_model(b"")
        self.assertEqual(len(strip.units), 2)
        self.assertTrue(strip.symbol.isEnabled())
        self.assertTrue(strip.footprint.isEnabled())
        self.assertFalse(strip.model.isEnabled())
        strip.select("C123")
        self.assertTrue(all(tile.asset is None for tile in strip.tiles))
        strip.select("")
        self.assertFalse(strip.timer.isActive())
        strip.deleteLater()

    def test_obsolete_model_render_cannot_replace_new_selection(self):
        strip = PreviewStrip()
        strip.select("C123")
        strip.set_model(OBJ)
        strip.select("C456")
        strip.timer.stop()
        QTest.qWait(100)
        self.assertIsNone(strip.mesh)
        self.assertIsNone(strip.model.asset)
        strip.set_model(OBJ)
        for _ in range(100):
            QTest.qWait(10)
            if strip.task is None:
                break
        self.assertIsNotNone(strip.model.asset)
        strip.deleteLater()

    def test_preview_is_cached_and_3d_model_waits_for_a_dwell(self):
        strip = PreviewStrip()
        strip.get = Mock()
        strip.select("C123")
        strip.timer.stop()
        strip.fetch()
        self.assertEqual(strip.get.call_count, 1)
        self.assertIn("/svgs", strip.get.call_args.args[0])
        self.assertFalse(strip.model_timer.isActive())

        strip.receive_drawings(json.dumps({"result": [{"docType": 2, "svg": SVG}]}).encode())
        self.assertTrue(strip.symbol.isEnabled())
        self.assertTrue(strip.model_timer.isActive())  # 3D model requested only after a pause
        strip.model_timer.stop()

        strip.select("C456")
        strip.select("C123")  # back to the cached part: no new request
        self.assertEqual(strip.get.call_count, 1)
        self.assertTrue(strip.symbol.isEnabled())
        strip.deleteLater()

    def test_preview_controls(self):
        strip = PreviewStrip()
        strip.footprint.set_asset(drawing(SVG, True))
        canvas = PreviewCanvas(strip.footprint, None)
        canvas.show()
        canvas.magnify(1.5)
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=QPoint(50, 50))
        QTest.mouseMove(canvas, QPoint(90, 90))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=QPoint(90, 90))
        self.assertFalse(canvas.offset.isNull())
        self.assertEqual(canvas.zoom, 1.5)
        canvas.reset()
        self.assertTrue(canvas.offset.isNull())
        self.assertEqual(canvas.zoom, 1)
        canvas.close()
        strip.deleteLater()

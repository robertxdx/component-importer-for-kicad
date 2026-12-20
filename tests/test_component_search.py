from decimal import Decimal
import json
import os
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from PyQt6.QtNetwork import QNetworkReply
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from component_importer.component_query import parse_query, specifications
from component_importer.gui_search_tab import SearchTab, sorted_parts
from component_importer.online_component_search import LcscProvider


INDEX = {"components": [
    {"lcsc": 6186, "mfr": "AMS1117-3.3", "package": "SOT-223", "stock": 999},
    {"lcsc": "C123", "mfr": "Another", "package": "SOT-89"},
]}
PRODUCT = {"code": 200, "result": {
    "productCode": "C6186", "productModel": "AMS1117-3.3",
    "brandNameEn": "Advanced Monolithic Systems", "encapStandard": "SOT-223",
    "stockNumber": 1250, "pdfUrl": "https://datasheet.lcsc.com/test.pdf",
    "productPriceList": [{"ladder": 50, "usdPrice": 0.1574}, {"ladder": 5, "usdPrice": "0.2032"},
                         {"ladder": 100}, {"ladder": 500, "usdPrice": "NaN"}],
}}


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.provider = LcscProvider()

    def test_exact_or_query(self):
        self.assertEqual(self.provider.exact_code(" c6186 "), "C6186")
        query = "C++ & 10k/0603"
        self.assertFalse(self.provider.exact_code(query))
        for url in (self.provider.search_url(query), self.provider.catalog_url(query)):
            self.assertEqual(parse_qs(urlsplit(url).query)["q"], [query])

    def test_results_are_unique_and_valid(self):
        rows = INDEX["components"] + [None, {"lcsc": "file://bad"}, {"lcsc": "C6186"}]
        parts = self.provider.parse_results({"components": rows})
        self.assertEqual([p.code for p in parts], ["C6186", "C123"])
        self.assertEqual(parts[0].mpn, "AMS1117-3.3")
        self.assertEqual(self.provider.parse_results({"components": []}), [])
        with self.assertRaises(ValueError):
            self.provider.parse_results({"error": "temporarily unavailable"})

    def test_details_check_code_and_price_breaks(self):
        details = self.provider.parse_details(PRODUCT, "C6186")
        self.assertEqual(details.stock, 1250)
        self.assertEqual(details.prices, ((5, Decimal("0.2032")), (50, Decimal("0.1574"))))
        self.assertEqual(details.datasheet, PRODUCT["result"]["pdfUrl"])
        with self.assertRaises(ValueError):
            self.provider.parse_details(PRODUCT, "C123")
        self.assertIsNone(self.provider.parse_details({"code": 200, "result": None}, "C123"))

    def test_missing_and_untrusted_fields(self):
        data = {"code": 200, "result": {
            "productCode": "C123", "pdfUrl": "file:///local",
            "productImages": ["https://assets.lcsc.com.other.example/photo.jpg"],
        }}
        details = self.provider.parse_details(data, "C123")
        self.assertIsNone(details.stock)
        self.assertEqual((details.datasheet, details.image, details.prices), ("", "", ()))


    def test_passive_shorthand_and_base_units(self):
        for text in ("10k ohm 0603", "0603 10KΩ", "10000 ohms 0603", "10k 0603"):
            query = parse_query(text)
            self.assertEqual(query.requirements, ("10kΩ",))
            url = urlsplit(self.provider.lookup_url(query))
            self.assertEqual(url.path, "/resistors/list.json")
            self.assertEqual(parse_qs(url.query), {"resistance": ["10000"], "package": ["0603"]})
        self.assertEqual(parse_query("4k7 0805").requirements, ("4.7kΩ",))
        self.assertEqual(parse_query("0.1 µF 0402").requirements, ("100nF",))
        self.assertEqual(parse_query("AMS1117-3.3").keywords, "AMS1117-3.3")

    def test_resistor_value_package_and_tolerance(self):
        rows = [
            ("0603", "10kΩ ±1% 100mW Chip Resistor"),
            ("0603", "10kΩ ±5% Chip Resistor"),
            ("0603", "10kΩ ±1% NTC Thermistors"),
            ("0603", "110kΩ ±1% Chip Resistor"),
            ("0603x4", "10kΩ ±1% Resistor Networks"),
            ("0805", "10kΩ ±1% Chip Resistor"),
        ]
        parts = self.provider.parse_results({"resistors": [
            {"lcsc": i, "package": package, "description": desc, "price1": 0.0007}
            for i, (package, desc) in enumerate(rows, 1)
        ]})
        query = parse_query("10k ohm 0603 1%")
        self.assertEqual([p.code for p in parts if query.matches(p)], ["C1"])
        self.assertEqual(parts[0].index_price, Decimal("0.0007"))

    def test_buck_voltage_and_topology(self):
        query = parse_query("buck 3.3v")
        self.assertEqual(query, parse_query("step down 3V3"))
        self.assertEqual(query, parse_query("3300 mV", "Buck converters"))
        parts = self.provider.parse_results({"components": [
            {"lcsc": i, "description": desc} for i, desc in enumerate((
                "150kHz 2A 2mA 3.3V 4.5V~40V Buck Buck Built-in Fixed",
                "3.3V 2A Buck-Boost Fixed",
                "3.3V ~ 5V 2A Buck Fixed",
                "3.3V 2A Buck Adjustable",
                "13.3V 2A Buck Fixed",
                "3.3V 2A Boost Fixed",
            ), 1)
        ]})
        self.assertEqual([p.code for p in parts if query.matches(p)], ["C1"])
        self.assertEqual(parts[0].specs.current, "2A")
        ldo = specifications("3.3V 12V 40uV 6mA 1A 49dB@(120Hz) Fixed LDO")
        self.assertEqual((ldo.voltage, ldo.frequency), ("3.3V", ""))

    def test_numeric_sort_keeps_unknowns_last(self):
        parts = self.provider.parse_results({"components": [
            {"lcsc": 1, "stock": 10, "price": "0.12", "description": "500mA Buck"},
            {"lcsc": 2, "stock": 0, "price": "0.015", "description": "2A Buck"},
            {"lcsc": 3, "price": "NaN"},
        ]})
        for field, descending, first in (
            ("index_price", False, "C2"), ("index_price", True, "C1"),
            ("index_stock", True, "C1"), ("index_stock", False, "C2"),
        ):
            ordered = sorted_parts(parts, field, descending)
            self.assertEqual((ordered[0].code, ordered[-1].code), (first, "C3"))


class SearchTabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen"}):
            cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tab = SearchTab()
        self.tab.network = Mock()
        self.tab.network.get.side_effect = lambda request: Mock()

    def tearDown(self):
        self.tab.cancel_request()
        self.tab.deleteLater()

    def finish(self, reply, data):
        reply.error.return_value = QNetworkReply.NetworkError.NoError
        reply.bytesAvailable.return_value = 200
        reply.readAll.return_value = json.dumps(data).encode()
        reply.finished.connect.call_args.args[0]()

    def test_direct_search_and_actions(self):
        self.tab.try_example("c6186")
        request = self.tab.network.get.call_args.args[0]
        self.assertEqual(request.url().host(), "wmsc.lcsc.com")
        self.finish(self.tab.pending, PRODUCT)
        self.assertEqual(self.tab.table.rowCount(), 1)
        self.assertIn("1,250", self.tab.stock.text())
        self.assertTrue(self.tab.datasheet.isEnabled())
        with patch.object(self.tab, "open_url") as opened:
            self.tab.datasheet.click()
            opened.assert_called_once_with(PRODUCT["result"]["pdfUrl"])
        with patch.object(self.tab, "copy_value") as copied:
            self.tab.copy_code.click()
            copied.assert_called_once_with("C6186")
        self.assertEqual(self.tab.network.get.call_count, 1)

    def test_changing_row_cancels_stale_detail(self):
        self.tab.try_example("regulator")
        self.finish(self.tab.pending, INDEX)
        self.tab.load_details()
        pending = self.tab.pending
        self.tab.table.setCurrentCell(1, 0)
        pending.abort.assert_called_once()
        self.finish(pending, PRODUCT)
        self.assertEqual(self.tab.selected.code, "C123")
        self.assertFalse(self.tab.datasheet.isEnabled())

    def test_empty_and_failed_search(self):
        self.tab.try_example(" ")
        self.tab.network.get.assert_not_called()
        self.tab.try_example("regulator")
        self.finish(self.tab.pending, {"components": []})
        self.assertIn("No indexed matches", self.tab.message.text())
        self.tab.search()
        self.finish(self.tab.pending, None)
        self.assertIn("unavailable", self.tab.message.text())
        self.assertTrue(self.tab.catalog_button.isEnabled())

    def test_category_shortcut_and_sorting(self):
        self.tab.browse_category("Resistors")
        self.finish(self.tab.pending, {"components": [
            {"lcsc": 1, "package": "0603", "stock": 5, "price": 0.02,
             "description": "10kΩ ±5% Chip Resistor"},
            {"lcsc": 2, "package": "0603", "stock": 0, "price": 0.01,
             "description": "10kΩ ±1% Chip Resistor"},
            {"lcsc": 3, "package": "0805", "stock": 100, "price": 0.03,
             "description": "10kΩ ±5% Chip Resistor"},
        ]})
        self.assertEqual(self.tab.query_edit.text(), "Resistors")
        self.assertEqual(self.tab.query.category, "Resistors")
        self.assertEqual([self.tab.order.itemText(i) for i in range(self.tab.order.count())],
                         ["Name", "Price", "Package", "Stock"])
        self.assertIn("3 matches", self.tab.count.text())
        self.tab.sort_column(5)
        self.assertEqual(self.tab.table.item(0, 1).text(), "C2")
        self.tab.sort_column(5)
        self.assertEqual(self.tab.table.item(0, 1).text(), "C3")
        self.tab.sort_column(4)
        self.assertTrue(self.tab.direction.isChecked())
        self.assertEqual(self.tab.table.item(0, 1).text(), "C3")

    def test_passive_endpoint_falls_back_to_general_lookup(self):
        self.tab.try_example("10k ohm 0603")
        self.finish(self.tab.pending, {"resistors": []})
        self.assertEqual(self.tab.network.get.call_args.args[0].url().path(), "/api/search")
        self.finish(self.tab.pending, {"components": []})
        self.assertEqual(self.tab.network.get.call_count, 2)

    def test_explicit_download_uses_configured_folder_and_selected_part(self):
        self.tab.update_config(Mock(downloads_folder="Old", auto_import_enabled=False))
        self.tab.try_example("regulator")
        self.finish(self.tab.pending, INDEX)
        self.tab.update_config(Mock(downloads_folder="Selected", auto_import_enabled=False))
        with patch("component_importer.gui_search_tab.download_kicad_zip",
                   return_value=("Selected/C123.zip", False)) as download:
            self.tab.table.setCurrentCell(1, 0)
            download.assert_not_called()
            self.tab.download_button.click()
            self.tab.table.setCurrentCell(0, 0)
            self.assertFalse(self.tab.download_button.isEnabled())
            for _ in range(100):
                QTest.qWait(10)
                if self.tab.download is None:
                    break
            download.assert_called_once_with("C123", "Selected")
            self.assertTrue(self.tab.download_button.isEnabled())
            self.assertIn("C123.zip", self.tab.download_status.text())
            self.assertIn("No 3D model", self.tab.download_status.text())
            self.assertIn("Manual Import", self.tab.download_status.text())

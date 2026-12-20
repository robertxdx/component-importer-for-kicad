from decimal import Decimal
import json
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from PyQt6.QtCore import Qt
from PyQt6.QtNetwork import QNetworkReply
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox

from component_importer.bom_io import export_bom_csv, read_bom_csv
from component_importer.component_query import normalize_package, parse_query, specifications
from component_importer.gui_search_tab import SearchTab, sorted_parts
from component_importer.online_component_search import LcscProvider, Part
from component_importer.search_store import BomItem, SearchStore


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

    def test_part_tier_and_stock_flags_from_index(self):
        parts = self.provider.parse_results({"components": [
            {"lcsc": 1, "is_basic": True, "stock": 10, "in_stock": True},
            {"lcsc": 2, "is_preferred": True, "stock": 0, "in_stock": False},
            {"lcsc": 3},
        ]})
        self.assertEqual([part.tier for part in parts], ["Basic", "Preferred", ""])
        self.assertEqual([part.tier_rank for part in parts], [2, 1, None])
        self.assertIs(parts[0].in_stock, True)
        self.assertIs(parts[1].in_stock, False)
        self.assertIsNone(parts[2].in_stock)


class QueryRangeTests(unittest.TestCase):
    def parts(self):
        rows = [
            (1, "100nF 50V X7R ±10% MLCC Capacitor 0402"),
            (2, "100nF 16V X5R ±20% MLCC Capacitor 0402"),
            (3, "100nF 6.3V X5R ±20% MLCC Capacitor 0402"),
        ]
        return [Part(f"C{code}", f"MPN{code}", "0402", text, specifications(text), 100, None)
                for code, text in rows]

    def test_operators_and_between_ranges(self):
        parts = self.parts()
        cases = {
            "100nF 25V+ 0402": ["C1"],
            "100nF >=16V 0402": ["C1", "C2"],
            "100nF <=10V 0402": ["C3"],
            "100nF 10V..16V 0402": ["C2"],
            "100nF >= 16V 0402": ["C1", "C2"],
        }
        for text, expected in cases.items():
            query = parse_query(text)
            self.assertEqual([part.code for part in parts if query.matches(part)], expected, text)

    def test_range_parts_are_not_also_exact_requirements(self):
        query = parse_query("100nF 16V+ 0402")
        self.assertEqual(query.requirements, ("100nF",))
        self.assertEqual(query.ranges, ((">=", "16V"),))
        self.assertEqual(query.package, "0402")

    def test_metric_package_aliases(self):
        self.assertEqual(parse_query("10k ohm 1608").package, "0603")
        self.assertEqual(normalize_package("1005"), "0402")
        self.assertEqual(normalize_package("0603"), "0603")
        part = Part("C1", "MPN", "0402", "10kΩ Chip Resistor", specifications("10kΩ Chip Resistor"))
        self.assertTrue(parse_query("10k ohm 1005").matches(part))
        self.assertFalse(parse_query("10k ohm 1608").matches(part))


class SearchTabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen"}):
            cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        store_dir = TemporaryDirectory()
        self.addCleanup(store_dir.cleanup)
        self.store = SearchStore(store_dir.name)
        self.tab = SearchTab(store=self.store)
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
        self.tab.set_query_text("Resistors")
        self.tab.search()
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
        self.tab.sort_column(6)
        self.assertEqual(self.tab.table.item(0, 1).text(), "C2")
        self.tab.sort_column(6)
        self.assertEqual(self.tab.table.item(0, 1).text(), "C3")
        self.tab.sort_column(5)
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
        emitted = []
        self.tab.importRequested.connect(emitted.append)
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
            self.assertIn("Importing", self.tab.download_status.text())
            # Import to KiCad always asks the window to import, regardless of auto-import
            self.assertEqual(emitted, ["Selected/C123.zip"])

    def test_tier_and_stock_filters_hide_rows(self):
        self.tab.try_example("regulator")
        self.finish(self.tab.pending, {"components": [
            {"lcsc": 1, "mfr": "A", "package": "SOT-23", "stock": 100, "description": "LDO Fixed", "is_basic": True},
            {"lcsc": 2, "mfr": "B", "package": "SOT-23", "stock": 0, "description": "LDO Fixed", "is_preferred": True},
            {"lcsc": 3, "mfr": "C", "package": "SOT-23", "description": "LDO Fixed"},
        ]})
        self.assertEqual(self.tab.table.rowCount(), 3)

        self.tab.sort_column(3)
        self.assertEqual(self.tab.sort_field(), "tier_rank")
        self.assertEqual(self.tab.table.item(0, 3).text(), "Preferred")
        self.tab.sort_column(3)
        self.assertEqual(self.tab.table.item(0, 3).text(), "Basic")

        self.tab.basic_filter.setChecked(True)
        self.assertEqual(self.tab.table.rowCount(), 2)
        self.assertIn("2 shown of 3", self.tab.count.text())

        self.tab.stock_filter.setChecked(True)
        self.assertEqual(self.tab.table.rowCount(), 1)
        self.assertEqual(self.tab.table.item(0, 1).text(), "C1")

        self.tab.basic_filter.setChecked(False)
        self.tab.stock_filter.setChecked(False)
        self.assertEqual(self.tab.table.rowCount(), 3)

    def test_no_assembly_matches_cancels_pending_details(self):
        self.tab.try_example("regulator")
        self.finish(self.tab.pending, {"components": [
            {"lcsc": 1, "mfr": "A", "stock": 0, "description": "LDO Fixed"},
        ]})
        self.tab.stock_filter.setChecked(True)
        self.assertEqual(self.tab.table.rowCount(), 0)
        self.assertFalse(self.tab.details_timer.isActive())
        self.assertIn("JLC assembly", self.tab.description.text())
        self.tab.stock_filter.setChecked(False)
        self.assertEqual(self.tab.selected.code, "C1")

    def test_clear_returns_to_recent_queries_and_cancels_lookup(self):
        self.tab.try_example("regulator")
        self.finish(self.tab.pending, INDEX)
        self.tab.query_edit.clear()
        self.assertTrue(self.tab.results.isHidden())
        self.assertFalse(self.tab.recent.isHidden())
        self.assertFalse(self.tab.details_timer.isActive())
        self.assertIsNone(self.tab.selected)
        self.tab.recent_row.itemAt(1).widget().click()
        self.assertEqual(self.tab.query_edit.text(), "regulator")
        self.assertIsNotNone(self.tab.pending)

    def test_empty_lists_keep_their_own_actions(self):
        self.tab.favorites_button.click()
        self.assertTrue(self.tab.favorites_button.isChecked())
        self.assertTrue(self.tab.query_bar.isHidden())
        self.assertTrue(self.tab.suggestions.isHidden())
        self.assertFalse(self.tab.empty_action.isHidden())
        self.tab.bom_button.click()
        self.assertFalse(self.tab.bom_bar.isHidden())
        self.assertTrue(self.tab.suggestions.isHidden())
        self.tab.empty_action.click()
        self.assertTrue(self.tab.search_view_button.isChecked())
        self.assertFalse(self.tab.query_bar.isHidden())
        self.assertFalse(self.tab.suggestions.isHidden())

    def test_typing_does_not_search_until_enter_or_the_button(self):
        self.tab.try_example("regulator")
        self.finish(self.tab.pending, INDEX)
        self.assertEqual(self.tab.history, ["regulator"])
        self.assertEqual(self.tab.completer_model.stringList(), ["regulator"])
        self.tab.cancel_request()  # drop the pending details lookup of the selected row

        # Typing must not start a search on its own
        before = self.tab.network.get.call_count
        self.tab.query_edit.setText("buck")
        QTest.qWait(700)  # longer than the old debounce delay
        self.assertEqual(self.tab.network.get.call_count, before)
        self.assertEqual(self.tab.query_edit.text(), "buck")

        # Enter runs the search and records the query
        self.tab.query_edit.returnPressed.emit()
        self.finish(self.tab.pending, INDEX)
        self.assertEqual(self.tab.history, ["buck", "regulator"])
        self.assertEqual(self.store.load_history(), ["buck", "regulator"])

        # The Search button does the same without the keyboard
        self.tab.query_edit.setText("ldo")
        self.assertEqual(self.tab.network.get.call_count, before + 1)
        self.tab.search_button.click()
        self.finish(self.tab.pending, INDEX)
        self.assertEqual(self.tab.history, ["ldo", "buck", "regulator"])

    def test_favorite_toggle_stores_part_and_marks_row(self):
        self.tab.try_example("c6186")
        self.finish(self.tab.pending, PRODUCT)
        self.assertEqual(self.tab.favorite_button.text(), "☆ Add to favorites")

        self.tab.favorite_button.click()

        self.assertIn("C6186", self.tab.favorites)
        self.assertIn("★", self.tab.favorite_button.text())
        self.assertEqual(self.tab.favorites_button.text(), "Favorites (1)")
        self.assertTrue(self.tab.table.item(0, 0).text().startswith("★ "))
        saved = self.store.load_favorites()
        self.assertEqual(list(saved), ["C6186"])
        self.assertEqual(saved["C6186"].stock, 1250)
        self.assertEqual(saved["C6186"].price, "0.1574")

        self.tab.favorite_button.click()
        self.assertNotIn("C6186", self.tab.favorites)
        self.assertEqual(self.store.load_favorites(), {})
        self.assertFalse(self.tab.table.item(0, 0).text().startswith("★"))

    def test_favorites_view_shows_cached_values_and_refreshes(self):
        self.tab.try_example("c6186")
        self.finish(self.tab.pending, PRODUCT)
        self.tab.favorite_button.click()
        self.tab.cancel_request()

        self.tab.favorites_button.click()

        self.assertEqual(self.tab.view, "favorites")
        self.assertEqual(self.tab.table.rowCount(), 1)
        self.assertEqual(self.tab.table.item(0, 1).text(), "C6186")
        self.assertIn("1,250", self.tab.table.item(0, 5).text())
        self.assertIn("0.1574", self.tab.table.item(0, 6).text())
        self.assertEqual(self.tab.count.text(), "1 favorite")
        # Opening the view refreshes stock and price from LCSC
        refreshed = {"code": 200, "result": {**PRODUCT["result"], "stockNumber": 42,
                     "productPriceList": [{"ladder": 1, "usdPrice": 0.5}]}}
        self.finish(self.tab.pending, refreshed)

        self.assertEqual(self.tab.table.item(0, 5).text(), "42")
        self.assertIn("0.5", self.tab.table.item(0, 6).text())
        self.assertEqual(self.store.load_favorites()["C6186"].stock, 42)
        self.assertEqual(self.tab.refresh_queue, [])

        # Typing a new search leaves the favorites view
        self.tab.try_example("regulator")
        self.assertEqual(self.tab.view, "search")
        self.assertEqual(self.tab.table.horizontalHeaderItem(3).text(), "JLC tier")

    def test_browse_categories_shortcuts_are_gone(self):
        self.assertFalse(hasattr(self.tab, "browse"))
        self.assertFalse(hasattr(self.tab, "browse_category"))
        self.assertIn("Type a part number", self.tab.empty_hint.text())


class BomTests(unittest.TestCase):
    def setUp(self):
        store_dir = TemporaryDirectory()
        self.addCleanup(store_dir.cleanup)
        self.store = SearchStore(store_dir.name)
        self.tab = SearchTab(store=self.store)
        self.tab.network = Mock()
        self.tab.network.get.side_effect = lambda request: Mock()
        self.tab.update_config(Mock(downloads_folder="Watch"))

    def finish(self, reply, payload):
        reply.error.return_value = QNetworkReply.NetworkError.NoError
        reply.bytesAvailable.return_value = 1
        reply.readAll.return_value = json.dumps(payload).encode()
        reply.finished.connect.call_args.args[0]()

    def add_part(self, query="c6186", quantity=1):
        self.tab.try_example(query)
        self.finish(self.tab.pending, PRODUCT)
        self.tab.quantity_spin.setValue(quantity)
        self.tab.bom_add_button.click()

    def add_two_from_index(self):
        self.tab.try_example("regulator")
        self.finish(self.tab.pending, INDEX)
        for row, quantity in ((0, 2), (1, 3)):
            self.tab.table.setCurrentCell(row, 0)
            self.tab.quantity_spin.setValue(quantity)
            self.tab.bom_add_button.click()
        self.tab.cancel_request()

    def open_bom(self):
        self.tab.bom_button.click()
        self.assertEqual(self.tab.view, "bom")

    def test_add_to_bom_with_quantity_persists(self):
        self.add_part(quantity=25)

        self.assertIn("C6186", self.tab.bom)
        self.assertEqual(self.tab.bom["C6186"].quantity, 25)
        self.assertEqual(self.tab.bom["C6186"].stock, 1250)
        self.assertEqual(self.tab.bom_button.text(), "BOM (1)")
        self.assertEqual(self.tab.bom_add_button.text(), "Update BOM (×25)")
        saved = self.store.load_bom()
        self.assertEqual(saved["C6186"].quantity, 25)
        self.assertTrue(saved["C6186"].selected)

    def test_add_to_bom_again_updates_quantity(self):
        self.add_part(quantity=5)
        self.tab.quantity_spin.setValue(12)
        self.tab.bom_add_button.click()

        self.assertEqual(len(self.tab.bom), 1)
        self.assertEqual(self.tab.bom["C6186"].quantity, 12)
        self.assertEqual(self.store.load_bom()["C6186"].quantity, 12)

    def test_bom_view_checkboxes_and_quantity_edits_persist(self):
        self.add_two_from_index()
        self.open_bom()

        self.assertEqual(self.tab.table.rowCount(), 2)
        self.assertEqual(self.tab.count.text(), "BOM  ·  2 parts  ·  5 pcs")
        self.assertFalse(self.tab.table.isColumnHidden(3))
        self.assertFalse(self.tab.bom_bar.isHidden())
        self.assertEqual(self.tab.table.item(0, 0).checkState(), Qt.CheckState.Checked)

        first = self.tab.table.item(0, 1).text()
        self.tab.table.item(0, 0).setCheckState(Qt.CheckState.Unchecked)
        self.assertFalse(self.store.load_bom()[first].selected)
        self.assertEqual(self.tab.bom_summary.text(), "2 lines  ·  5 pcs  ·  1 selected")

        self.tab.table.cellWidget(0, 3).setValue(7)
        self.assertEqual(self.store.load_bom()[first].quantity, 7)
        self.assertEqual(self.tab.count.text(), "BOM  ·  2 parts  ·  10 pcs")

    def test_bom_select_all_and_delete_selected(self):
        self.add_two_from_index()
        self.open_bom()

        self.tab.bom_select_all.setChecked(False)
        self.assertFalse(any(record.selected for record in self.tab.bom.values()))
        self.assertFalse(self.tab.download_button.isEnabled())
        self.assertFalse(self.tab.bom_delete_button.isEnabled())

        self.tab.bom_select_all.setChecked(True)
        self.assertTrue(all(record.selected for record in self.tab.bom.values()))
        self.assertTrue(self.tab.download_button.isEnabled())

        # Untick one line, then delete only the ticked line
        self.tab.table.item(1, 0).setCheckState(Qt.CheckState.Unchecked)
        kept = self.tab.table.item(1, 1).text()
        self.tab.bom_delete_button.click()

        self.assertEqual(list(self.tab.bom), [kept])
        self.assertEqual(self.tab.table.rowCount(), 1)
        self.assertEqual(self.tab.bom_button.text(), "BOM (1)")
        self.assertEqual(list(self.store.load_bom()), [kept])

        # Deleting the last line keeps the BOM view open on the empty state
        self.assertFalse(self.tab.bom_delete_button.isEnabled())
        self.tab.bom_select_all.setChecked(True)
        self.tab.bom_delete_button.click()
        self.assertEqual(self.tab.bom, {})
        self.assertEqual(self.tab.view, "bom")
        self.assertIn("BOM is empty", self.tab.message.text())
        self.assertTrue(self.tab.bom_csv_import_button.isEnabled())
        self.assertFalse(self.tab.bom_export_button.isEnabled())
        self.assertFalse(self.tab.bom_bar.isHidden())

    def test_bom_import_selected_downloads_only_ticked_lines(self):
        self.add_two_from_index()
        self.open_bom()
        self.tab.table.item(1, 0).setCheckState(Qt.CheckState.Unchecked)
        first = self.tab.table.item(0, 1).text()
        emitted = []
        self.tab.importRequested.connect(emitted.append)

        with patch("component_importer.gui_search_tab.download_kicad_zip",
                   side_effect=lambda code, folder: (f"{folder}/{code}.zip", True)) as download:
            self.tab.download_button.click()
            for _ in range(200):
                QTest.qWait(10)
                if self.tab.import_batch is None:
                    break
            download.assert_called_once_with(first, "Watch")

        self.assertEqual(emitted, [f"Watch/{first}.zip"])
        self.assertEqual(self.tab.download_status.text(),
                         "Imported all 1 BOM parts into your library.")
        self.assertTrue(self.tab.download_button.isEnabled())

    def test_bom_import_reports_a_failed_download_and_continues(self):
        self.add_two_from_index()
        self.open_bom()
        codes = [self.tab.table.item(row, 1).text() for row in range(2)]
        emitted = []
        self.tab.importRequested.connect(emitted.append)

        def fake_download(code, folder):
            if code == codes[0]:
                raise RuntimeError("easyeda2kicad missing")
            return f"{folder}/{code}.zip", False

        with patch("component_importer.gui_search_tab.download_kicad_zip", side_effect=fake_download):
            self.tab.download_button.click()
            for _ in range(200):
                QTest.qWait(10)
                if self.tab.import_batch is None:
                    break

        self.assertEqual(emitted, [f"Watch/{codes[1]}.zip"])
        self.assertEqual(self.tab.download_status.text(),
                         f"Imported 1 of 2 BOM parts. Failed: {codes[0]}.")

    def test_bom_view_refreshes_stock_and_price(self):
        self.add_part(quantity=3)
        self.open_bom()
        refreshed = {"code": 200, "result": {**PRODUCT["result"], "stockNumber": 77,
                     "productPriceList": [{"ladder": 1, "usdPrice": 0.42}]}}

        self.finish(self.tab.pending, refreshed)

        self.assertEqual(self.tab.table.item(0, 5).text(), "77")
        self.assertIn("0.42", self.tab.table.item(0, 6).text())
        self.assertEqual(self.store.load_bom()["C6186"].stock, 77)
        self.assertEqual(self.tab.refresh_queue, [])

    def test_favorites_view_shows_bom_column_and_removes_from_bom(self):
        self.add_part(quantity=25)
        self.tab.favorite_button.click()  # pin the same part
        self.tab.favorites_button.click()

        self.assertEqual(self.tab.view, "favorites")
        self.assertFalse(self.tab.table.isColumnHidden(3))
        self.assertEqual(self.tab.table.horizontalHeaderItem(3).text(), "BOM")
        self.assertEqual(self.tab.table.item(0, 3).text(), "×25")
        self.assertFalse(self.tab.remove_bom_button.isHidden())

        self.tab.remove_bom_button.click()

        self.assertEqual(self.tab.bom, {})
        self.assertEqual(self.store.load_bom(), {})
        self.assertEqual(self.tab.bom_button.text(), "BOM (0)")
        self.assertEqual(self.tab.table.item(0, 3).text(), "—")
        self.assertTrue(self.tab.remove_bom_button.isHidden())
        self.assertEqual(self.tab.bom_add_button.text(), "Add to BOM")

    def test_remove_from_bom_button_only_shows_for_bom_parts(self):
        self.add_part(quantity=3)
        self.assertFalse(self.tab.remove_bom_button.isHidden())

        self.tab.remove_bom_button.click()
        self.assertNotIn("C6186", self.tab.bom)
        self.assertTrue(self.tab.remove_bom_button.isHidden())
        self.assertEqual(self.tab.bom_button.text(), "BOM (0)")

        # The same button also works on a BOM row without leaving the BOM view
        self.tab.bom_add_button.click()
        self.tab.bom_button.click()
        self.assertEqual(self.tab.view, "bom")
        self.tab.remove_bom_button.click()
        self.assertEqual(self.tab.bom, {})
        self.assertIn("BOM is empty", self.tab.message.text())
        self.assertEqual(self.tab.view, "bom")

    def test_favorites_primary_button_follows_ticks(self):
        self.add_part(quantity=1)  # also the selected part
        self.tab.favorite_button.click()
        self.tab.favorites_button.click()
        self.assertEqual(self.tab.view, "favorites")
        self.assertFalse(self.tab.favorites_bar.isHidden())
        self.assertEqual(self.tab.favorites_summary.text(), "1 favorite  ·  1 selected")
        self.assertEqual(self.tab.download_button.text(), "Import selected to KiCad")
        self.assertTrue(self.tab.download_button.isEnabled())
        self.assertEqual(self.tab.table.item(0, 0).checkState(), Qt.CheckState.Checked)

        self.tab.favorites_select_all.setChecked(False)
        self.assertFalse(self.store.load_favorites()["C6186"].selected)
        self.assertEqual(self.tab.favorites_summary.text(), "1 favorite  ·  0 selected")
        self.assertEqual(self.tab.download_button.text(), "Import to KiCad")
        self.assertFalse(self.tab.download_button.isEnabled())

        self.tab.table.item(0, 0).setCheckState(Qt.CheckState.Checked)
        self.assertTrue(self.store.load_favorites()["C6186"].selected)
        self.assertEqual(self.tab.download_button.text(), "Import selected to KiCad")
        self.assertTrue(self.tab.download_button.isEnabled())

    def test_bulk_remove_favorites_preserves_unchecked_parts_and_bom(self):
        self.add_part(quantity=4)
        self.tab.favorite_button.click()
        for code in ("C999", "C888"):
            self.tab.try_example(code)
            self.finish(self.tab.pending, self.product_for(code, [(1, 0.5)]))
            self.tab.favorite_button.click()
        self.tab.favorites_button.click()
        saved_bom = self.store.load_bom()
        keep = next(i for i in range(3) if self.tab.table.item(i, 1).text() == "C888")
        self.tab.table.item(keep, 0).setCheckState(Qt.CheckState.Unchecked)
        with patch.object(QMessageBox, "question", side_effect=[
                QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Yes]) as confirm:
            self.tab.favorites_remove_button.click()
            self.assertIn("2 selected parts", confirm.call_args.args[2])
            self.assertEqual(len(self.store.load_favorites()), 3)
            self.tab.favorites_remove_button.click()
        self.assertEqual(set(self.store.load_favorites()), {"C888"})
        self.assertEqual(self.tab.table.rowCount(), 1)
        self.assertEqual(self.tab.table.item(0, 1).text(), "C888")
        self.assertFalse(self.tab.favorites_remove_button.isEnabled())
        self.assertEqual(self.store.load_bom(), saved_bom)
        self.assertEqual(self.tab.bom, saved_bom)

    def test_remove_all_favorites_keeps_empty_view(self):
        self.add_part()
        self.tab.favorite_button.click()
        self.tab.favorites_button.click()
        self.tab.favorites_select_all.setChecked(False)
        self.assertFalse(self.tab.favorites_remove_button.isEnabled())
        self.tab.favorites_select_all.setChecked(True)
        self.assertTrue(self.tab.favorites_remove_button.isEnabled())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            self.tab.favorites_remove_button.click()
        self.assertEqual(self.store.load_favorites(), {})
        self.assertEqual(self.tab.view, "favorites")
        self.assertEqual(self.tab.table.rowCount(), 0)
        self.assertEqual(self.tab.favorites_button.text(), "Favorites (0)")
        self.assertTrue(self.tab.favorites_bar.isHidden())
        self.assertFalse(self.tab.empty.isHidden())
        self.assertFalse(self.tab.refresh_queue)

    def test_favorites_import_selected_downloads_only_ticked(self):
        self.add_part(quantity=1)
        self.tab.favorite_button.click()  # C6186 is now pinned
        self.tab.try_example("C999")
        self.finish(self.tab.pending, self.product_for("C999", [(1, 0.5)]))
        self.tab.favorite_button.click()  # second pinned part
        self.assertEqual(len(self.tab.favorites), 2)

        self.tab.favorites_button.click()
        self.assertEqual(self.tab.table.rowCount(), 2)
        self.assertEqual(self.tab.favorites_summary.text(), "2 favorites  ·  2 selected")
        first = self.tab.table.item(0, 1).text()
        self.tab.table.item(0, 0).setCheckState(Qt.CheckState.Unchecked)
        emitted = []
        self.tab.importRequested.connect(emitted.append)

        with patch("component_importer.gui_search_tab.download_kicad_zip",
                   side_effect=lambda code, folder: (f"{folder}/{code}.zip", True)) as download:
            self.tab.download_button.click()
            for _ in range(200):
                QTest.qWait(10)
                if self.tab.import_batch is None:
                    break

        other = "C999" if first == "C6186" else "C6186"
        download.assert_called_once_with(other, "Watch")
        self.assertEqual(emitted, [f"Watch/{other}.zip"])
        self.assertEqual(self.tab.download_status.text(),
                         "Imported all 1 favorite parts into your library.")
        self.assertTrue(self.tab.download_button.isEnabled())

    def test_favorite_ticks_persist_between_sessions(self):
        self.add_part(quantity=1)
        self.tab.favorite_button.click()
        self.tab.favorites_button.click()
        self.tab.favorites_select_all.setChecked(False)

        reloaded = SearchTab(store=self.store)
        reloaded.network = Mock()
        reloaded.network.get.side_effect = lambda request: Mock()
        self.assertFalse(reloaded.favorites["C6186"].selected)
        reloaded.favorites_button.click()
        self.assertEqual(reloaded.download_button.text(), "Import to KiCad")
        self.assertFalse(reloaded.download_button.isEnabled())

    def test_view_switcher_tracks_the_view_and_restores_results(self):
        self.add_part(quantity=4)
        self.tab.favorite_button.click()
        self.assertTrue(self.tab.search_view_button.isChecked())

        self.tab.search_view_button.click()  # re-runs the last query
        self.finish(self.tab.pending, PRODUCT)
        self.assertEqual(self.tab.table.item(0, 1).text(), "C6186")

        self.tab.favorites_button.click()
        self.assertTrue(self.tab.favorites_button.isChecked())
        self.assertFalse(self.tab.search_view_button.isChecked())
        self.assertEqual(self.tab.view, "favorites")

        self.tab.bom_button.click()
        self.assertTrue(self.tab.bom_button.isChecked())
        self.assertFalse(self.tab.favorites_button.isChecked())
        self.assertEqual(self.tab.view, "bom")

        self.tab.search_view_button.click()
        self.assertTrue(self.tab.search_view_button.isChecked())
        self.assertFalse(self.tab.bom_button.isChecked())
        self.assertEqual(self.tab.view, "search")
        self.assertEqual(self.tab.query_edit.text(), "c6186")
        self.finish(self.tab.pending, PRODUCT)
        self.assertEqual(self.tab.table.rowCount(), 1)
        self.assertEqual(self.tab.table.item(0, 1).text(), "C6186")

    @staticmethod
    def product_for(code, ladder):
        return {"code": 200, "result": {
            "productCode": code, "productModel": "MPN", "encapStandard": "SOT-23",
            "stockNumber": 10,
            "productPriceList": [{"ladder": qty, "usdPrice": price} for qty, price in ladder],
        }}

    def test_bom_total_follows_the_lcsc_price_break_of_the_quantity(self):
        self.add_part(quantity=5)  # ladder: 5+ = 0.2032, 50+ = 0.1574
        self.open_bom()

        self.assertEqual(self.tab.table.item(0, 6).text(), "$0.2032")
        self.assertEqual(self.tab.bom_total_label.text(), "≈ $1.02")
        self.assertEqual(self.store.load_bom()["C6186"].prices,
                         [(5, 0.2032), (50, 0.1574)])

        # Crossing the 50+ break lowers the unit price and the total
        self.tab.table.cellWidget(0, 3).setValue(60)
        self.assertEqual(self.tab.table.item(0, 6).text(), "$0.1574")
        self.assertEqual(self.tab.bom_total_label.text(), "≈ $9.44")

        # A quantity below the first break uses the first break
        self.tab.table.cellWidget(0, 3).setValue(2)
        self.assertEqual(self.tab.table.item(0, 6).text(), "$0.2032")
        self.assertEqual(self.tab.bom_total_label.text(), "≈ $0.41")

    def test_bom_total_counts_only_priced_lines_and_ignores_ticks(self):
        self.add_two_from_index()
        self.open_bom()
        self.assertEqual(self.tab.bom_total_label.text(), "—")
        self.assertEqual(self.tab.bom_unpriced.text(), "2 unpriced")
        self.assertFalse(self.tab.bom_unpriced.isHidden())
        codes = [self.tab.table.item(row, 1).text() for row in range(2)]

        self.finish(self.tab.pending, self.product_for(codes[0], [(1, 0.5)]))
        self.assertEqual(self.tab.bom_total_label.text(), "≈ $1.00")
        self.assertEqual(self.tab.bom_unpriced.text(), "1 unpriced")
        self.finish(self.tab.pending, self.product_for(codes[1], [(1, 0.25)]))

        # 2 pcs × 0.50 + 3 pcs × 0.25
        self.assertEqual(self.tab.bom_total_label.text(), "≈ $1.75")
        self.assertTrue(self.tab.bom_unpriced.isHidden())

        self.tab.bom_select_all.setChecked(False)
        self.assertEqual(self.tab.bom_total_label.text(), "≈ $1.75")
        self.assertEqual(self.tab.bom_delete_button.isEnabled(), False)

    def test_primary_button_follows_bom_ticks(self):
        self.add_two_from_index()
        # Outside the BOM view the blue button is the usual single-part import
        self.tab.reset_search()
        self.assertEqual(self.tab.download_button.text(), "Import to KiCad")
        self.assertFalse(self.tab.download_button.isEnabled())

        self.open_bom()
        self.assertEqual(self.tab.download_button.text(), "Import selected to KiCad")
        self.assertTrue(self.tab.download_button.isEnabled())

        self.tab.bom_select_all.setChecked(False)
        self.assertEqual(self.tab.download_button.text(), "Import to KiCad")
        self.assertFalse(self.tab.download_button.isEnabled())

        self.tab.table.item(0, 0).setCheckState(Qt.CheckState.Checked)
        self.assertEqual(self.tab.download_button.text(), "Import selected to KiCad")
        self.assertTrue(self.tab.download_button.isEnabled())

        # Leaving the BOM view restores the normal single-part button
        self.tab.reset_search()
        self.assertEqual(self.tab.download_button.text(), "Import to KiCad")
        self.assertFalse(self.tab.download_button.isEnabled())

    def test_import_csv_adds_and_updates_lines(self):
        self.add_part(quantity=3)
        csv_path = self.store.directory / "jlc_bom.csv"
        csv_path.write_text(
            "Comment,Designator,Footprint,LCSC Part #,Quantity\n"
            "AMS1117-3.3,U1,SOT-223,C6186,12\n"
            "Another,U2,SOT-89,C123,5\n"
            "not a part,U3,0402,bad,4\n",
            encoding="utf-8",
        )
        with patch("component_importer.gui_search_tab.QFileDialog.getOpenFileName",
                   return_value=(str(csv_path), "CSV files (*.csv)")):
            self.tab.bom_csv_import_button.click()

        self.assertEqual(set(self.tab.bom), {"C6186", "C123"})
        self.assertEqual(self.tab.bom["C6186"].quantity, 12)
        self.assertEqual(self.tab.bom["C6186"].stock, 1250)  # cached LCSC data kept
        self.assertEqual(self.tab.bom["C123"].quantity, 5)
        self.assertEqual(self.tab.bom["C123"].mpn, "Another")
        self.assertEqual(self.tab.bom["C123"].package, "SOT-89")
        self.assertEqual(self.tab.bom_button.text(), "BOM (2)")
        self.assertEqual(self.tab.view, "bom")
        self.assertEqual(self.tab.table.rowCount(), 2)
        self.assertEqual(self.tab.download_status.text(),
                         "Imported 2 BOM lines (1 added, 1 updated), 1 skipped.")
        self.assertEqual(set(self.store.load_bom()), {"C6186", "C123"})

    def test_download_progress_and_failure_reach_the_log(self):
        self.tab.try_example("c6186")
        self.finish(self.tab.pending, PRODUCT)
        emitted = []
        self.tab.logMessage.connect(emitted.append)
        with patch("component_importer.gui_search_tab.download_kicad_zip",
                   return_value=("Watch/C6186.zip", False)):
            self.tab.download_button.click()
            for _ in range(150):
                QTest.qWait(10)
                if self.tab.download is None:
                    break
        self.assertEqual(emitted[0], "Downloading C6186 from EasyEDA…")
        self.assertIn("Saved C6186.zip to Watch.", emitted[1])

        emitted.clear()
        with patch("component_importer.gui_search_tab.download_kicad_zip",
                   side_effect=RuntimeError("EasyEDA is limiting requests from this computer (HTTP 403).")):
            self.tab.download_button.click()
            for _ in range(150):
                QTest.qWait(10)
                if self.tab.download is None:
                    break
        self.assertEqual(emitted, [
            "Downloading C6186 from EasyEDA…",
            "Download failed for C6186. EasyEDA is limiting requests from this computer (HTTP 403).",
        ])
        self.assertIn("Download failed for C6186", self.tab.download_status.text())

    def test_import_csv_without_codes_reports_it(self):
        csv_path = self.store.directory / "nothing.csv"
        csv_path.write_text("Quantity,Description\n5,Resistor\n", encoding="utf-8")
        with patch("component_importer.gui_search_tab.QFileDialog.getOpenFileName",
                   return_value=(str(csv_path), "CSV files (*.csv)")):
            self.tab.import_bom()

        self.assertEqual(self.tab.bom, {})
        self.assertIn("No LCSC part numbers", self.tab.download_status.text())

    def test_export_csv_writes_prices_and_reads_back(self):
        self.add_part(quantity=5)  # unit 0.2032, line total 1.016
        self.open_bom()
        target = self.store.directory / "out"
        with patch("component_importer.gui_search_tab.QFileDialog.getSaveFileName",
                   return_value=(str(target), "CSV files (*.csv)")):
            self.tab.bom_export_button.click()

        saved = target.with_suffix(".csv")
        self.assertTrue(saved.exists())
        self.assertIn("Exported 1 BOM line", self.tab.download_status.text())
        lines = saved.read_text(encoding="utf-8-sig").splitlines()
        self.assertEqual(lines[0].split(",")[:5],
                         ["Quantity", "LCSC", "MPN", "Package", "Description"])
        cells = lines[1].split(",")
        self.assertEqual(cells[0], "5")
        self.assertEqual(cells[1], "C6186")
        self.assertEqual(cells[5], "0.2032")
        self.assertEqual(cells[6], "1.016")
        rows, skipped = read_bom_csv(saved)
        self.assertEqual([(row.code, row.quantity) for row in rows], [("C6186", 5)])
        self.assertEqual(skipped, 0)


class BomIoTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def write(self, name, text):
        path = os.path.join(self.folder, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def test_reads_headerless_code_and_quantity_rows(self):
        path = self.write("plain.csv", "C6186,10\nc123,2\n")
        rows, skipped = read_bom_csv(path)
        self.assertEqual([(row.code, row.quantity) for row in rows],
                         [("C6186", 10), ("C123", 2)])
        self.assertEqual(skipped, 0)

    def test_duplicate_codes_add_their_quantities(self):
        path = self.write("dupes.csv", "LCSC,Quantity\nC6186,10\nC6186,5\n")
        rows, _ = read_bom_csv(path)
        self.assertEqual([(row.code, row.quantity) for row in rows], [("C6186", 15)])

    def test_semicolon_and_tab_delimiters_are_detected(self):
        semicolon = self.write("semi.csv", "LCSC;Quantity;Description\nC1;7;10k 1%\n")
        tabbed = self.write("tab.csv", "LCSC\tQty\tDescription\nC2\t9\t100nF\n")
        self.assertEqual([(r.code, r.quantity) for r in read_bom_csv(semicolon)[0]], [("C1", 7)])
        self.assertEqual([(r.code, r.quantity) for r in read_bom_csv(tabbed)[0]], [("C2", 9)])

    def test_invalid_rows_are_counted_as_skipped(self):
        path = self.write("mixed.csv", "LCSC,Qty\nC1,2\nnope,3\n,4\nC2,x\n")
        rows, skipped = read_bom_csv(path)
        self.assertEqual([(r.code, r.quantity) for r in rows], [("C1", 2), ("C2", 1)])
        self.assertEqual(skipped, 2)

    def test_export_quotes_descriptions_with_commas(self):
        items = {"C1": BomItem(code="C1", mpn="MPN1", package="0603",
                               description='10kΩ, 1%, "thick" film',
                               quantity=3, stock=120, price="0.01")}
        path = os.path.join(self.folder, "out.csv")
        from decimal import Decimal
        lines = export_bom_csv(items, path, lambda record: Decimal("0.01"))
        self.assertEqual(lines, 1)
        rows, skipped = read_bom_csv(path)
        self.assertEqual(rows[0].description, '10kΩ, 1%, "thick" film')
        self.assertEqual(rows[0].quantity, 3)
        self.assertEqual(skipped, 0)

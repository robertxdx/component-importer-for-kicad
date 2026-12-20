"""Catalog data and supplier-specific request/response mapping (no GUI or I/O)."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re
from urllib.parse import urlencode, urlsplit

from component_importer.component_query import Query, Specs, numeric_order, specifications


@dataclass(frozen=True)
class Part:
    code: str
    mpn: str
    package: str
    description: str
    specs: Specs = Specs()
    index_stock: int | None = None
    index_price: Decimal | None = None
    is_basic: bool = False
    is_preferred: bool = False
    in_stock: bool | None = None

    @property
    def tier(self) -> str:
        """JLCPCB assembly tier flag as shown next to the package."""
        if self.is_basic:
            return "Basic"
        if self.is_preferred:
            return "Preferred"
        return ""

    @property
    def tier_rank(self) -> int | None:
        """Sort key for the assembly tier; unknown tiers sort last."""
        if self.is_basic:
            return 2
        if self.is_preferred:
            return 1
        return None


@dataclass(frozen=True)
class PartDetails:
    part: Part
    manufacturer: str
    stock: int | None
    prices: tuple[tuple[int, Decimal], ...]
    datasheet: str
    image: str


def _text(value) -> str:
    return value.strip().replace("℃", "°C") if isinstance(value, str) else ""


def _lcsc_asset(url) -> str:
    url = _text(url)
    try:
        parsed = urlsplit(url)
    except ValueError:
        return ""
    if parsed.scheme == "https" and parsed.netloc in {
        "assets.lcsc.com", "datasheet.lcsc.com", "www.lcsc.com"
    }:
        return url
    return ""


def _price(value) -> Decimal | None:
    try:
        price = Decimal(str(value))
    except InvalidOperation:
        return None
    return price if price.is_finite() and 0 < price < 10**9 else None


def _prices(rows) -> tuple[tuple[int, Decimal], ...]:
    prices = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        try:
            quantity = int(row["ladder"])
            price = _price(row.get("usdPrice"))
        except (KeyError, ValueError, TypeError, OverflowError):
            continue
        if quantity > 0 and price is not None:
            prices.append((quantity, price))
    return tuple(sorted(prices))


class LcscProvider:
    """Discover codes via JLCSearch, then request only the selected product from LCSC."""

    name = "LCSC"
    index_name = "JLCSearch"
    examples = ("buck 3.3v", "10k ohm 0603", "100nF 0402", "C6186")
    limit = 500

    @staticmethod
    def exact_code(query: str) -> str:
        query = query.strip().upper()
        return query if re.fullmatch(r"C[0-9]{1,12}", query) else ""

    def search_url(self, query: str) -> str:
        return "https://jlcsearch.tscircuit.com/api/search?" + urlencode(
            {"q": query.strip(), "limit": self.limit}
        )

    def lookup_url(self, query: Query) -> str:
        # These category endpoints use base units. The general text index misses
        # many comparable parts, especially for decimal values and small packages.
        if not query.extra_text:
            for value in query.requirements:
                if value.endswith("Ω") and query.category == "Resistors":
                    path, field = "resistors", "resistance"
                elif value.endswith("F") and query.category == "Capacitors":
                    path, field = "capacitors", "capacitance"
                else:
                    continue
                params = {field: format(numeric_order(value)[0], "f")}
                if query.package:
                    params["package"] = query.package
                return f"https://jlcsearch.tscircuit.com/{path}/list.json?" + urlencode(params)
        return self.search_url(query.keywords)

    @staticmethod
    def catalog_url(query: str) -> str:
        return "https://www.lcsc.com/search?" + urlencode({"q": query.strip()})

    @staticmethod
    def product_url(code: str) -> str:
        return f"https://www.lcsc.com/product-detail/{code}.html"

    @staticmethod
    def details_url(code: str) -> str:
        return "https://wmsc.lcsc.com/ftps/wm/product/detail?" + urlencode(
            {"productCode": code}
        )

    def parse_results(self, data: dict) -> list[Part]:
        rows = data.get("components", data.get("resistors", data.get("capacitors")))
        if not isinstance(rows, list):
            raise ValueError("Invalid search response")
        results = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            number = str(row.get("lcsc", "")).upper()
            code = self.exact_code(number if number.startswith("C") else "C" + number)
            if code and code not in results:
                # The index's stock and price refer to assembly inventory, not LCSC.
                description = _text(row.get("description"))
                stock = row.get("stock")
                in_stock = row.get("in_stock")
                results[code] = Part(
                    code, _text(row.get("mfr")), _text(row.get("package")),
                    description, specifications(description),
                    stock if type(stock) is int and stock >= 0 else None,
                    _price(row.get("price", row.get("price1"))),
                    row.get("is_basic") is True,
                    row.get("is_preferred") is True,
                    in_stock if isinstance(in_stock, bool) else None,
                )
            if len(results) >= self.limit:
                break
        if rows and not results:
            raise ValueError("No valid part numbers")
        return list(results.values())

    @staticmethod
    def parse_details(data: dict, code: str) -> PartDetails | None:
        if data.get("code") != 200 or "result" not in data:
            raise ValueError("Invalid product response")
        row = data["result"]
        if row is None:
            return None
        if not isinstance(row, dict) or row.get("productCode") != code:
            raise ValueError("Unexpected product code")
        part = Part(
            code, _text(row.get("productModel")), _text(row.get("encapStandard")),
            _text(row.get("productIntroEn")) or _text(row.get("productNameEn")),
        )
        stock = row.get("stockNumber")
        images = row.get("productImages")
        return PartDetails(
            part, _text(row.get("brandNameEn")),
            stock if type(stock) is int and stock >= 0 else None,
            _prices(row.get("productPriceList")),
            _lcsc_asset(row.get("pdfUrl")),
            _lcsc_asset(images[0]) if isinstance(images, list) and images else "",
        )

"""Persist recent searches, favourite parts and the BOM for the Search tab."""

from dataclasses import asdict, dataclass, field
from pathlib import Path
import json

from component_importer.app_paths import user_data_dir

# How many recent queries are remembered for the search box completer
MAX_HISTORY = 15

HISTORY_FILENAME = "search_history.json"
FAVORITES_FILENAME = "search_favorites.json"
BOM_FILENAME = "search_bom.json"


@dataclass
class FavoritePart:
    """One pinned part plus the last stock/price seen for it."""

    code: str
    mpn: str = ""
    package: str = ""
    description: str = ""
    stock: int | None = None
    price: str = ""
    selected: bool = True


@dataclass
class BomItem:
    """One BOM line: a part, the needed quantity, and its tick state."""

    code: str
    mpn: str = ""
    package: str = ""
    description: str = ""
    quantity: int = 1
    stock: int | None = None
    price: str = ""
    selected: bool = True
    # LCSC price ladder as (quantity, unit price) pairs for the listed quantity
    prices: list[tuple[int, float]] = field(default_factory=list)


class SearchStore:
    """Small JSON store beside the app config; unreadable files fall back to empty."""

    def __init__(self, directory: str | Path | None = None):
        self.directory = Path(directory) if directory else user_data_dir()

    @property
    def history_path(self) -> Path:
        return self.directory / HISTORY_FILENAME

    @property
    def favorites_path(self) -> Path:
        return self.directory / FAVORITES_FILENAME

    @property
    def bom_path(self) -> Path:
        return self.directory / BOM_FILENAME

    @staticmethod
    def _read(path: Path, default):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default

    @staticmethod
    def _write(path: Path, payload) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = path.with_name(path.name + ".tmp")
            temp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            temp_path.replace(path)
        except OSError:
            # Losing history or favourites must never interrupt a search
            pass

    # -- recent searches -------------------------------------------------

    def load_history(self) -> list[str]:
        data = self._read(self.history_path, [])
        if not isinstance(data, list):
            return []
        return [item for item in data if isinstance(item, str) and item.strip()][:MAX_HISTORY]

    def save_history(self, queries: list[str]) -> None:
        self._write(self.history_path, list(queries)[:MAX_HISTORY])

    def remember(self, query: str) -> list[str]:
        """Move query to the front of the history and return the new list."""
        query = query.strip()
        history = [item for item in self.load_history() if item != query]
        if query:
            history.insert(0, query)
        history = history[:MAX_HISTORY]
        self.save_history(history)
        return history

    # -- favourite parts -------------------------------------------------

    def load_favorites(self) -> dict[str, FavoritePart]:
        data = self._read(self.favorites_path, [])
        favorites: dict[str, FavoritePart] = {}
        for row in data if isinstance(data, list) else []:
            if not isinstance(row, dict):
                continue
            code = row.get("code")
            if not isinstance(code, str) or not code:
                continue
            stock = row.get("stock")
            favorites[code] = FavoritePart(
                code=code,
                mpn=row.get("mpn") if isinstance(row.get("mpn"), str) else "",
                package=row.get("package") if isinstance(row.get("package"), str) else "",
                description=row.get("description") if isinstance(row.get("description"), str) else "",
                stock=stock if type(stock) is int and stock >= 0 else None,
                price=row.get("price") if isinstance(row.get("price"), str) else "",
                selected=row.get("selected") is not False,
            )
        return favorites

    def save_favorites(self, favorites: dict[str, FavoritePart]) -> None:
        self._write(
            self.favorites_path,
            [
                {
                    "code": favorite.code,
                    "mpn": favorite.mpn,
                    "package": favorite.package,
                    "description": favorite.description,
                    "stock": favorite.stock,
                    "price": favorite.price,
                    "selected": favorite.selected,
                }
                for favorite in favorites.values()
            ],
        )

    # -- bill of materials -----------------------------------------------

    def load_bom(self) -> dict[str, BomItem]:
        data = self._read(self.bom_path, [])
        items: dict[str, BomItem] = {}
        for row in data if isinstance(data, list) else []:
            if not isinstance(row, dict):
                continue
            code = row.get("code")
            if not isinstance(code, str) or not code:
                continue
            quantity = row.get("quantity")
            stock = row.get("stock")
            prices = []
            for pair in row.get("prices") if isinstance(row.get("prices"), list) else []:
                if isinstance(pair, (list, tuple)) and len(pair) == 2:
                    step, unit = pair
                    if type(step) is int and step > 0 and isinstance(unit, (int, float)):
                        prices.append((step, float(unit)))
            items[code] = BomItem(
                code=code,
                mpn=row.get("mpn") if isinstance(row.get("mpn"), str) else "",
                package=row.get("package") if isinstance(row.get("package"), str) else "",
                description=row.get("description") if isinstance(row.get("description"), str) else "",
                quantity=quantity if type(quantity) is int and quantity > 0 else 1,
                stock=stock if type(stock) is int and stock >= 0 else None,
                price=row.get("price") if isinstance(row.get("price"), str) else "",
                selected=row.get("selected") is not False,
                prices=prices,
            )
        return items

    def save_bom(self, items: dict[str, BomItem]) -> None:
        self._write(self.bom_path, [asdict(item) for item in items.values()])

"""Interpret common component shorthand and compare it with indexed specifications."""

from dataclasses import dataclass
from decimal import Decimal
import re


# Display name, index keyword, query aliases, and catalog description pattern.
CATEGORIES = {
    "Resistors": ("resistor", r"resistors?|res", r"\bresistors?\b(?! networks?| arrays?)"),
    "Capacitors": ("capacitor", r"capacitors?|caps?", r"\bcapacitors?\b|MLCC"),
    "Inductors": ("inductor", r"inductors?", r"\binductors?\b"),
    "LEDs": ("LED", r"leds?", r"\bleds?\b(?! drivers?| mounting| isolation| holders?)"),
    "Buck converters": ("buck", r"(?:buck|step[ -]?down)(?: converters?)?", r"\bbuck\b"),
    "Boost converters": ("boost", r"(?:boost|step[ -]?up)(?: converters?)?", r"\bboost\b"),
    "LDO regulators": ("LDO", r"ldos?(?: regulators?)?|low drop[ -]?out", r"\bLDO\b|low drop"),
    "MOSFETs": ("MOSFET", r"mosfets?", r"\bMOSFETs?\b(?! drivers?)"),
    "Diodes": ("diode", r"diodes?", r"\bdiodes?\b"),
    "Microcontrollers": ("microcontroller", r"microcontrollers?|mcus?", r"microcontroller|\bMCUs?\b"),
    "Connectors": ("connector", r"connectors?", r"connector|headers?|sockets?"),
    "Crystals": ("crystal", r"crystals?", r"\bcrystals?\b"),
}
REGULATORS = {"Buck converters", "Boost converters", "LDO regulators"}
PASSIVES = {"Ω": "Resistors", "F": "Capacitors", "H": "Inductors"}
PACKAGE = re.compile(
    r"\b(?:01005|0201|0402|0603|0805|1206|1210|1812|2010|2512"
    r"|1005|1608|2012|3216|3225|4532|5025|6332)\b"
)
# Metric SMD sizes that are unambiguous, mapped to the imperial code LCSC uses
PACKAGE_ALIASES = {
    "1005": "0402", "1608": "0603", "2012": "0805", "3216": "1206",
    "3225": "1210", "4532": "1812", "5025": "2010", "6332": "2512",
}
SCALES = {"p": -12, "n": -9, "u": -6, "m": -3, "": 0, "k": 3, "M": 6}
QUANTITY = re.compile(
    r"(?<![\w.~@/+-])(\d+(?:\.\d+)?)\s*([pnumkµμ]?)\s*"
    r"(ohms?|Ω|F|H|V|A|W|Hz|%)(?![\w~@])", re.I
)

# Range conditions: ">= 16V", "≥ 16V", "16V+", "10kΩ..100kΩ" or "10k..100kΩ"
_NUMBER = r"(\d+(?:\.\d+)?)\s*([pnumkµμ]?)\s*"
_UNIT = r"(ohms?|Ω|F|H|V|A|W|Hz|%)"
RANGE_BETWEEN = re.compile(_NUMBER + _UNIT + r"?\s*\.\.\s*" + _NUMBER + _UNIT, re.I)
RANGE_OPERATOR = re.compile(r"(>=|<=|≥|≤)\s*" + _NUMBER + _UNIT, re.I)
RANGE_PLUS = re.compile(_NUMBER + _UNIT + r"\s*\+", re.I)


def normalize_package(code):
    """Map a metric SMD package code to the imperial one LCSC uses."""
    return PACKAGE_ALIASES.get(code, code)


def canonical(number, prefix, unit):
    """Use one engineering scale per value, e.g. 0.1 µF and 100 nF."""
    unit = {"ohm": "Ω", "ohms": "Ω", "ω": "Ω", "hz": "Hz"}.get(unit.lower(), unit.upper())
    if prefix != "M":
        prefix = prefix.lower().replace("µ", "u").replace("μ", "u")
    value = Decimal(number) * Decimal(10) ** SCALES[prefix]
    choices = SCALES if unit != "%" else {"": 0}
    scale = next((p for p in reversed(choices) if value >= Decimal(10) ** choices[p]), "")
    return f"{(value / Decimal(10) ** choices[scale]).normalize():f}{scale}{unit}"


def quantities(text):
    text = re.sub(r"\s*~\s*", "~", text)
    text = re.sub(r"@\([^)]*\)", "@", text)
    return [canonical(*match.groups()) for match in QUANTITY.finditer(text)]


def numeric_order(text):
    match = QUANTITY.fullmatch(text)
    if not match:
        return Decimal(0), text
    number, prefix, _ = match.groups()
    return Decimal(number) * Decimal(10) ** SCALES.get(prefix, 0), text


def quantity_unit(text):
    """Unit of a canonical quantity string, for example '10kΩ' -> 'Ω'."""
    return "Hz" if text.endswith("Hz") else text[-1:]


def extract_ranges(text):
    """Pull range conditions such as '>=16V', '16V+' or '10k..100kΩ' out of text."""
    ranges = []

    def between(match):
        number1, prefix1, unit1, number2, prefix2, unit2 = match.groups()
        unit = unit1 or unit2
        ranges.append((">=", canonical(number1, prefix1, unit)))
        ranges.append(("<=", canonical(number2, prefix2, unit)))
        return " "

    def operator(match):
        symbol, number, prefix, unit = match.groups()
        ranges.append((">=" if symbol in (">=", "≥") else "<=", canonical(number, prefix, unit)))
        return " "

    def plus(match):
        number, prefix, unit = match.groups()
        ranges.append((">=", canonical(number, prefix, unit)))
        return " "

    text = RANGE_BETWEEN.sub(between, text)
    text = RANGE_OPERATOR.sub(operator, text)
    text = RANGE_PLUS.sub(plus, text)
    return tuple(ranges), text


# Check one range condition against the numeric specifications of a part
def range_matches(specs, operator, target):
    values = [value for value in (
        specs.value, specs.tolerance, specs.power, specs.voltage,
        specs.current, specs.frequency,
    ) if value]
    unit = quantity_unit(target)
    limit, _ = numeric_order(target)
    for value in values:
        if quantity_unit(value) != unit:
            continue
        number, _ = numeric_order(value)
        if operator == ">=" and number >= limit:
            return True
        if operator == "<=" and number <= limit:
            return True
    return False


def category_of(description):
    # A buck-boost is a different topology from a simple step-down converter.
    if re.search(r"\bbuck[- /]boost\b", description, re.I):
        return "Buck-boost converters"
    if re.search(r"resistor networks?|resistor arrays?|thermistors?|potentiometers?", description, re.I):
        return ""
    for category, (_, _, pattern) in CATEGORIES.items():
        if re.search(pattern, description, re.I):
            return category
    return ""


@dataclass(frozen=True)
class Specs:
    category: str = ""
    value: str = ""
    tolerance: str = ""
    power: str = ""
    voltage: str = ""
    current: str = ""
    output: str = ""
    frequency: str = ""
    dielectric: str = ""
    color: str = ""
    channel: str = ""

    def summary(self):
        items = (self.value, self.color, self.channel, self.tolerance, self.power, self.voltage,
                 self.current, self.output, self.frequency, self.dielectric)
        return "  ·  ".join(filter(None, items))


def specifications(description):
    category = category_of(description)
    values = quantities(description)

    def highest(unit):
        return max((v for v in values if v.endswith(unit)), key=numeric_order, default="")

    output = ""
    if category in REGULATORS:
        if re.search(r"\badjustable\b", description, re.I):
            output = "Adjustable"
        elif re.search(r"\bfixed\b", description, re.I):
            output = "Fixed"
    voltages = [v for v in values if v.endswith("V")]
    # A linear regulator can list both input and output as single voltages.
    voltage = highest("V")
    if category in REGULATORS:
        # Microvolt figures typically describe noise, not the output set point.
        voltages = [v for v in voltages if not v.endswith("uV")]
        choose = max if category == "Boost converters" else min
        voltage = choose(voltages, key=numeric_order, default="") if output == "Fixed" else ""
    dielectric = re.search(r"\b(?:[XYZ]\d[A-Z]|C0G|NP0)\b", description)
    color = re.search(r"\b(?:red|green|blue|white|yellow|orange|amber|RGB)\b", description, re.I)
    channel = re.search(r"\b[NP]-channel\b", description, re.I)
    return Specs(
        category=category,
        value=next((v for v in values if PASSIVES.get(v[-1]) == category), ""),
        tolerance=highest("%"), power=highest("W"), voltage=voltage,
        current=highest("A"), output=output, frequency=highest("Hz"),
        dielectric=dielectric[0] if dielectric and category == "Capacitors" else "",
        color=color[0].title() if color and category == "LEDs" else "",
        channel=channel[0] if channel and category == "MOSFETs" else "",
    )


@dataclass(frozen=True)
class Query:
    keywords: str
    category: str = ""
    package: str = ""
    requirements: tuple[str, ...] = ()
    output: str = ""
    extra_text: str = ""
    ranges: tuple[tuple[str, str], ...] = ()

    def matches(self, part):
        specs = part.specs
        if self.category and specs.category != self.category:
            return False
        if self.package and normalize_package(part.package.split(" ", 1)[0]) != self.package:
            return False
        if self.output and self.output != specs.output:
            return False
        for value in self.requirements:
            if value not in (specs.value, specs.tolerance, specs.power, specs.voltage,
                             specs.current, specs.frequency):
                return False
        for operator, target in self.ranges:
            if not range_matches(specs, operator, target):
                return False
        return True

    def rank(self, part):
        # Keep the index's ordering for otherwise equivalent matches.
        mpn = part.mpn.casefold()
        text = self.keywords.casefold()
        if self.category:
            return (not bool(part.specs.summary()),)
        return (mpn != text, not mpn.startswith(text), not bool(part.specs.summary()))


def parse_query(text, category=""):
    text = text.strip().replace("±", "")
    if re.search(r"\bbuck[- /]boost\b", text, re.I):
        return Query(text, category)
    for name, (_, aliases, _) in CATEGORIES.items():
        pattern = rf"(?<!\S)(?:{aliases})(?!\S)"
        if re.search(pattern, text, re.I):
            category = category or name
            if name == category:
                text = re.sub(pattern, " ", text, flags=re.I)
            break

    # Compact resistor notation, including 4k7 and 2R2.
    text = re.sub(r"\b(\d+)([kKrRM])(\d+)\b", r"\1.\3\2", text)
    text = re.sub(r"\b(\d+(?:\.\d+)?)[rR]\b", r"\1Ω", text)
    text = re.sub(r"\b(\d+(?:\.\d+)?)\s*([kKM])\b(?!\s*(?:ohms?|Ω)\b)", r"\1\2Ω", text, flags=re.I)
    text = re.sub(r"\b(\d+)[vV](\d+)\b", r"\1.\2V", text)
    ranges, text = extract_ranges(text)
    values = quantities(text)
    remainder = QUANTITY.sub(" ", text)
    package = PACKAGE.search(remainder) if not re.fullmatch(r"\S+-\S+", text) else None
    package_code = normalize_package(package[0]) if package else ""
    if not category:
        category = next((PASSIVES[v[-1]] for v in values if v[-1] in PASSIVES), "")
    if not category:
        category = next((PASSIVES[quantity_unit(target)] for _, target in ranges
                         if quantity_unit(target) in PASSIVES), "")
    output = ""
    if category in REGULATORS:
        if re.search(r"\badjustable\b", text, re.I):
            output = "Adjustable"
        elif any(v.endswith("V") for v in values) or re.search(r"\bfixed\b", text, re.I):
            output = "Fixed"
        remainder = re.sub(r"\b(?:adjustable|fixed)\b", " ", remainder, flags=re.I)

    keyword = CATEGORIES[category][0] if category else ""
    # The index often misses exact values with a literal 'ohm' or tolerance.
    # Request a broad set, then require exact specifications locally.
    terms = [v.removesuffix("Ω") for v in values if not v.endswith("%")]
    if category in PASSIVES.values() and package and any(v[-1] in PASSIVES for v in values):
        keyword = ""
    keywords = " ".join(" ".join([keyword, *terms, remainder, output]).split())
    return Query(keywords or text.strip(), category, package_code,
                 tuple(values), output, PACKAGE.sub("", remainder).strip(), ranges)

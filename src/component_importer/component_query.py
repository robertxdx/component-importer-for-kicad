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
PACKAGE = re.compile(r"\b(?:01005|0201|0402|0603|0805|1206|1210|1812|2010|2512)\b")
SCALES = {"p": -12, "n": -9, "u": -6, "m": -3, "": 0, "k": 3, "M": 6}
QUANTITY = re.compile(
    r"(?<![\w.~@/+-])(\d+(?:\.\d+)?)\s*([pnumkµμ]?)\s*"
    r"(ohms?|Ω|F|H|V|A|W|Hz|%)(?![\w~@])", re.I
)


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

    def matches(self, part):
        specs = part.specs
        if self.category and specs.category != self.category:
            return False
        if self.package and self.package != part.package.split(" ", 1)[0]:
            return False
        if self.output and self.output != specs.output:
            return False
        for value in self.requirements:
            if value not in (specs.value, specs.tolerance, specs.power, specs.voltage,
                             specs.current, specs.frequency):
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
    values = quantities(text)
    remainder = QUANTITY.sub(" ", text)
    package = PACKAGE.search(remainder) if not re.fullmatch(r"\S+-\S+", text) else None
    if not category:
        category = next((PASSIVES[v[-1]] for v in values if v[-1] in PASSIVES), "")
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
    return Query(keywords or text.strip(), category, package[0] if package else "",
                 tuple(values), output, PACKAGE.sub("", remainder).strip())

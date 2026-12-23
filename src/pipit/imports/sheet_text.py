"""The text a workbook shows for a number: ``33.825``, ``1,250``, ``45%``, ``1/3/24 7:45``.

Follows what Apache POI's ``DataFormatter`` gives Scythebill for the formats bird lists use
(General, decimals, thousands, percent, literal text, dates and times), so a cell reads the
same in both. A format outside those (fractions, conditions) is shown as General. POI leaves
the quotes around a date format's literal text; Pipit doesn't.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Context, Decimal

#: Built-in formats that are dates whatever their text (``DateUtil.isInternalDateFormat``).
_DATE_FORMAT_IDS = frozenset({*range(0x0E, 0x17), 0x2D, 0x2E, 0x2F})
_ELAPSED = re.compile(r"^\[([hH]+|[mM]+|[sS]+)\]")
_LOCALE = re.compile(r"\[\$([^\]-]*)(?:-[^\]]*)?\]")
_BRACKETS = re.compile(r"\[[a-zA-Z]+\d*\]")
_DATE_LETTERS = re.compile(r"[yYmMdDhHsS]")
_DATE_FORMAT = re.compile(r'^[\[\]yYmMdDhHsS\-T/年月日,. :"\\]+0*[ampAMP/]*$')
_AM_PM = re.compile(r"AM/PM|A/P", re.IGNORECASE)
_DIGITS = re.compile(r"[#0?][#0?,]*(?:\.[#0?]*)?(?:E[+-]?0+)?|\.[#0?]+")
_DATE_TOKEN = re.compile(
    r"\[[hH]+\]|\[[mM]+\]|\[[sS]+\]|AM/PM|am/pm|A/P|a/p|[yY]+|[mM]+|[dD]+|[hH]+|[sS]+(?:\.0+)?"
    r'|"[^"]*"|\\.|.',
    re.DOTALL,
)
_TEN_FIGURES = Context(prec=10, rounding=ROUND_HALF_UP)


def is_date_format(format_id: int, text: str) -> bool:
    """``DateUtil.isADateFormat``."""
    if format_id in _DATE_FORMAT_IDS:
        return True
    text = re.sub(r"\\([-,. \\])", r"\1", text).replace(";@", "")
    if _ELAPSED.match(text):
        return True
    text = re.sub(r"^\[DBNum[123]\]|^\[\$-.*?\]", "", text)
    text = re.sub(r"^\[[a-zA-Z]+\]", "", text)
    first, separator, rest = text.partition(";")
    if first and separator and rest:
        text = first
    return bool(_DATE_LETTERS.search(text) and _DATE_FORMAT.match(text))


def moment_of(serial: float, *, since_1904: bool = False) -> datetime:
    """``DateUtil.getLocalDateTime``: a day count as a date and time. A time alone is on
    1899-12-31."""
    days = int(serial)
    if since_1904:
        base = datetime(1904, 1, 1)
    else:  # Excel's 1900 has a February 29
        base = datetime(1899, 12, 31) if days < 61 else datetime(1899, 12, 30)
    return base + timedelta(days=days, milliseconds=int((serial - days) * 86_400_000 + 0.5))


def number_text(value: float, format_id: int, text: str, *, since_1904: bool = False) -> str:
    if value >= 0 and is_date_format(format_id, text):
        return _date_text(value, text, moment_of(value, since_1904=since_1904))
    return _number_text(value, text)


# ------------------------------------------------------------------ numbers


def general_text(value: float) -> str:
    """``ExcelGeneralNumberFormat``: ten significant figures, no trailing zeros."""
    size = abs(value)
    if size >= 1e11 or 0 < size <= 1e-10:
        mantissa, exponent = f"{Decimal(value):.5E}".split("E")
        mantissa = mantissa.rstrip("0").rstrip(".")
        return f"{mantissa}E{'+' if int(exponent) >= 0 else ''}{int(exponent)}"
    if value == int(value) or size >= 1e10:
        return str(int(Decimal(value).to_integral_value(ROUND_HALF_UP)))
    shown = f"{_TEN_FIGURES.create_decimal(Decimal(value)):f}"
    return shown.rstrip("0").rstrip(".") if "." in shown else shown


def _number_text(value: float, text: str) -> str:
    text = _BRACKETS.sub("", _LOCALE.sub(r"\1", text))
    if not text or "General" in text or text == "@" or "[" in text or re.search(r"[#?0]/", text):
        return general_text(value)
    sections = _sections(text)
    section = sections[0]
    if value < 0 and len(sections) > 1:
        section, value = sections[1], -value
    elif value == 0 and len(sections) > 2:
        section = sections[2]
    # Literal text is kept aside, so its characters aren't read as digits
    literals: list[str] = []

    def aside(match: re.Match[str]) -> str:
        found = match.group()
        literals.append(found[1:-1] if found.startswith('"') else
                        " " if found.startswith("_") else
                        "" if found.startswith("*") else found[1:])  # fmt: skip
        return chr(0xE000 + len(literals) - 1)

    section = re.sub(r'"[^"]*"|\\.|_.|\*.', aside, section)
    percent = section.count("%")
    match = _DIGITS.search(section)
    if match is None:
        shown = section if len(sections) > 1 or literals else general_text(value)
    else:
        number = _digits_text(Decimal(value).scaleb(2 * percent), match.group())
        shown = section[: match.start()] + number + section[match.end() :]
    return re.sub("[\ue000-\uf8ff]", lambda found: literals[ord(found.group()) - 0xE000], shown)


def _sections(text: str) -> list[str]:
    sections = [""]
    for part in re.findall(r'"[^"]*"|\\.|.', text, re.DOTALL):
        if part == ";":
            sections.append("")
        else:
            sections[-1] += part
    return sections


def _digits_text(value: Decimal, pattern: str) -> str:
    pattern, exponent, _ = pattern.partition("E")
    whole, _, decimals = pattern.partition(".")
    if exponent:
        shown = f"{value:.{len(decimals)}E}"
        mantissa, power = shown.split("E")
        return f"{mantissa}E{power[0]}{int(power[1:]):02d}"
    thousands = "," in whole.rstrip(",")
    value = value.scaleb(-3 * (len(whole) - len(whole.rstrip(","))))
    rounded = value.quantize(Decimal(1).scaleb(-len(decimals)), ROUND_HALF_UP)
    sign, digits = ("-" if rounded < 0 else ""), f"{abs(rounded):f}"
    before, _, after = digits.partition(".")
    before = before.lstrip("0").rjust(whole.count("0"), "0")
    while len(after) > decimals.count("0") and after.endswith("0"):
        after = after[:-1]
    if thousands:
        before = re.sub(r"(?<=\d)(?=(\d{3})+$)", ",", before)
    return sign + (before or "0") + (f".{after}" if after else "")


# ------------------------------------------------------------------ dates


def _date_text(serial: float, text: str, moment: datetime) -> str:
    text = _LOCALE.sub("", text).split(";")[0]
    if text in ("", "General"):
        text = "m/d/yy"
    tokens = _DATE_TOKEN.findall(text)
    twelve = _AM_PM.search(text) is not None
    shown = []
    for index, token in enumerate(tokens):
        letter = token[0].lower()
        if token.startswith("["):
            unit = {"h": 24, "m": 24 * 60, "s": 86_400}[token[1].lower()]
            shown.append(str(int(serial * unit + 1e-6)).rjust(len(token) - 2, "0"))
        elif token[0] == '"':
            shown.append(token[1:-1])
        elif token[0] == "\\":
            shown.append(token[1:])
        elif _AM_PM.fullmatch(token):
            shown.append("AM" if moment.hour < 12 else "PM")
        elif letter == "m" and len(token) < 3 and _is_minutes(tokens, index):
            shown.append(str(moment.minute).rjust(len(token), "0"))
        elif letter in "ymdhs":
            shown.append(_date_part(moment, letter, token, twelve=twelve))
        else:
            shown.append(token)
    return "".join(shown)


def _is_minutes(tokens: list[str], index: int) -> bool:
    """An "m" is minutes right after hours or right before seconds, else a month."""

    def nearest(others: list[str]) -> str:
        return next((t.strip("[")[0].lower() for t in others
                     if t.strip("[")[:1].lower() in tuple("ymdhs")), "")  # fmt: skip

    return nearest(tokens[:index][::-1]) == "h" or nearest(tokens[index + 1 :]) == "s"


def _date_part(moment: datetime, letter: str, token: str, *, twelve: bool) -> str:
    width = len(token)
    if letter == "y":
        return f"{moment.year % 100:02d}" if width == 2 else str(moment.year)
    if letter == "m":
        if width >= 3:
            return moment.strftime("%b" if width == 3 else "%B")
        return str(moment.month).rjust(width, "0")
    if letter == "d":
        if width >= 3:
            return moment.strftime("%a" if width == 3 else "%A")
        return str(moment.day).rjust(width, "0")
    if letter == "h":
        hour = (moment.hour % 12 or 12) if twelve else moment.hour
        return str(hour).rjust(width, "0")
    seconds, point, fraction = token.partition(".")
    thousandths = f"{moment.microsecond // 1000:03d}"
    return str(moment.second).rjust(len(seconds), "0") + point + thousandths[: len(fraction)]

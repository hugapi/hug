"""Data formats for selected explorer fields. These rules never authorize a call."""

if __package__:
    from ._eligibility import _HEX_CODECS, _NETWORK_COMPARISONS
else:  # Standalone -I -S worker
    from _eligibility import _HEX_CODECS, _NETWORK_COMPARISONS


def _hex_bytes(text):
    try:
        data = bytes.fromhex(text)
    except ValueError:
        raise ValueError("enter hexadecimal byte pairs such as 41 ff") from None
    if len(data) > 1024:
        raise ValueError("enter at most 1024 bytes in hexadecimal")
    return data


def _translation_table(text):
    if text == "null":
        return None
    table = _hex_bytes(text)
    if len(table) != 256:
        raise ValueError("enter 256 hexadecimal bytes from bytes.maketrans or null")
    return table


def _decimal(text):
    from decimal import Context, Decimal, InvalidOperation

    try:
        # Reject malformed text even if the caller disabled the decimal trap.
        value = (
            Decimal(text, context=Context(traps=[InvalidOperation]))
            if type(text) is str
            else None
        )
    except InvalidOperation:
        value = None
    if value is None:
        raise ValueError("enter a decimal such as 12.50")
    return value


def _context(data):
    from decimal import Context

    if (
        type(data) is not dict
        or data.keys() - {"prec", "rounding"}
        or type(data.get("prec")) is not int
        or not 1 <= data["prec"] <= 1000
        or type(data.get("rounding", "")) is not str
    ):
        raise ValueError('enter {"prec": 6} (1–1000) with optional rounding')
    try:
        return Context(**data)
    except TypeError:
        raise ValueError(
            "choose a decimal rounding mode such as ROUND_HALF_UP"
        ) from None


def _fraction(text):
    from fractions import Fraction

    if type(text) is str and len(text) <= 1000:
        if "/" in text:
            try:
                return Fraction(text)
            except (ValueError, ZeroDivisionError):
                pass
        else:
            return Fraction(_from_decimal(text))
    raise ValueError("enter a small decimal or a ratio such as 3/4")


def _from_decimal(text):
    value = _decimal(text)
    if (
        not value.is_finite()
        or len(text) > 1000
        or abs(value.as_tuple().exponent) > 1000
    ):
        raise ValueError(
            "enter a finite decimal of at most 1000 characters and exponent within ±1000"
        )
    return value


def _offset(text):
    import re
    from datetime import timedelta

    if text in ("UTC", "Z"):
        return timedelta()
    if type(text) is not str or not re.fullmatch(
        r"[+-](?:[01][0-9]|2[0-3]):[0-5][0-9]", text
    ):
        raise ValueError("enter UTC or a fixed offset such as +05:30")
    delta = timedelta(hours=int(text[1:3]), minutes=int(text[4:]))
    return -delta if text[0] == "-" else delta


def _zone(text):
    from datetime import timezone

    return None if text == "null" else timezone(_offset(text))


def _date(text):
    from datetime import date

    return date.fromisoformat(text)


def _time(text):
    from datetime import time

    return time.fromisoformat(text)


def _when(text):
    from datetime import datetime

    return None if text == "null" else datetime.fromisoformat(text)


def _address(text):
    from ipaddress import ip_address

    if type(text) is not str or len(text) > 64 or "%" in text:
        raise ValueError("enter one IPv4 or IPv6 address without a scope ID")
    return ip_address(text)


def _network(text):
    from ipaddress import ip_network

    if type(text) is not str or len(text) > 64 or "%" in text:
        raise ValueError("enter an address or aligned CIDR network without a scope ID")
    return ip_network(text)


def _networks(items):
    if type(items) is not list or not 1 <= len(items) <= 256:
        raise ValueError('enter 1–256 addresses or networks, e.g. ["192.0.2.0/24"]')
    networks = []
    for index, item in enumerate(items):
        try:
            network = _network(item)
        except ValueError:
            raise ValueError(
                f"item {index + 1} needs an address or aligned CIDR network"
            ) from None
        if networks and networks[0].version != network.version:
            raise ValueError("use either IPv4 or IPv6 throughout the list")
        networks.append(network)
    return networks


def _namespace(text):
    import uuid

    namespaces = {
        "DNS": uuid.NAMESPACE_DNS,
        "URL": uuid.NAMESPACE_URL,
        "OID": uuid.NAMESPACE_OID,
        "X500": uuid.NAMESPACE_X500,
    }
    if text not in namespaces:
        raise ValueError("choose a UUID namespace")
    return namespaces[text]


def _normal(data):
    from statistics import NormalDist
    from sys import float_info

    if (
        type(data) is not dict
        or data.keys() != {"mu", "sigma"}
        or any(
            type(x) not in (float, int) or not -float_info.max <= x <= float_info.max
            for x in data.values()
        )
        or data["sigma"] <= 0
    ):
        raise ValueError(
            'enter finite numbers like {"mu": 0, "sigma": 1} with positive sigma'
        )
    return NormalDist(**data)


# Keys are exact operations and argument names, independent of stub spelling.
_FIELDS = {}


def _fields(module, operations, names, convert, prefix=""):
    for operation in operations.split():
        for name in names.split():
            _FIELDS[module, prefix + operation, name] = convert


_fields(
    "decimal",
    "abs canonical is_canonical copy_abs copy_decimal copy_negate exp is_finite is_infinite is_nan "
    "is_normal is_qnan is_signed is_snan is_subnormal is_zero ln log10 logb "
    "logical_invert minus next_minus next_plus normalize number_class plus sqrt "
    "to_eng_string to_integral to_integral_exact to_integral_value to_sci_string",
    "x",
    _decimal,
    "Context.",
)
_fields(
    "decimal",
    "add compare compare_signal compare_total compare_total_mag copy_sign divide "
    "divide_int divmod logical_and logical_or logical_xor max max_mag min min_mag "
    "multiply next_toward quantize remainder remainder_near rotate same_quantum "
    "scaleb shift subtract",
    "x y",
    _decimal,
    "Context.",
)
_fields("decimal", "Context.fma", "x y z", _decimal)
_fields("decimal", "Context.power", "a b modulo", _decimal)

_WITH_OTHER = (
    "compare compare_signal compare_total compare_total_mag copy_sign fma "
    "logical_and logical_or logical_xor max max_mag min min_mag next_toward "
    "remainder_near rotate same_quantum scaleb shift"
)
_fields("decimal", _WITH_OTHER, "other", _decimal, "Decimal.")
_fields("decimal", "Decimal.fma", "third", _decimal)
_fields("decimal", "Decimal.quantize", "exp", _decimal)
_fields("decimal", "Decimal", "context", _context)
_fields(
    "decimal",
    _WITH_OTHER + " exp is_normal is_subnormal ln log10 logb logical_invert "
    "next_minus next_plus normalize number_class quantize sqrt to_eng_string "
    "to_integral to_integral_exact to_integral_value",
    "context",
    _context,
    "Decimal.",
)
_fields("fractions", "Fraction", "numerator denominator", _fraction)
_fields("fractions", "Fraction.from_decimal", "dec", _from_decimal)
_fields(
    "datetime",
    "datetime time datetime.replace time.replace datetime.combine",
    "tzinfo",
    _zone,
)
_fields("datetime", "datetime.combine", "date", _date)
_fields("datetime", "datetime.combine", "time", _time)
_fields("datetime", "timezone", "offset", _offset)
_fields("email.utils", "format_datetime", "dt", _when)
_fields("builtins", "bytes.translate bytearray.translate", "table", _translation_table)
_fields("datetime", "timezone.dst timezone.tzname timezone.utcoffset", "dt", _when)
_fields("ipaddress", "summarize_address_range", "first last", _address)
_fields("ipaddress", "collapse_addresses", "addresses", _networks)
for _owner in ("IPv4Network.", "IPv6Network."):
    _fields("ipaddress", _NETWORK_COMPARISONS, "other", _network, _owner)
for _module in _HEX_CODECS:
    _fields(_module, "Codec.decode", "input", _hex_bytes)
_fields("gzip", "decompress", "data", _hex_bytes)
_fields("pickle", "decode_long", "data", _hex_bytes)
_fields("uuid", "uuid3 uuid5", "namespace", _namespace)
_fields("statistics", "NormalDist.overlap", "other", _normal)


def _rule(module, operation, key):
    if key.startswith("new."):
        operation = operation.partition(".")[0]
        key = key[4:]
    return _FIELDS.get((module, operation, key))


def adapt_field(module, operation, field):
    """Keep exact decimal digits out of the automatic JSON float parser."""
    if (
        module == "array"
        and operation in {"array.append", "array.insert", "array.remove"}
        and field["name"] == "v"
    ):
        # Typecode selects either a number or a Unicode character.
        return dict(field, control="auto")
    if (module, operation) == ("gzip", "compress"):
        if field["name"] == "data":
            return dict(field, control="utf8")
        if field["name"] == "mtime":
            return dict(field, control="integer", required=True, default="")
    if (module, operation) == ("pickle", "encode_long"):
        return dict(field, control="integer")
    if module in {"email._header_value_parser", "importlib.metadata._collections"}:
        return dict(field, control="text")
    if module == "http" and field["name"] == "new.value":
        return dict(
            field, control="integer" if operation.startswith("HTTPStatus.") else "text"
        )
    if module == "email._encoded_words" and field["name"] in {"bstring", "encoded"}:
        return dict(field, control="utf8")
    rule = _rule(module, operation, field["name"])
    if rule is _namespace:
        return dict(field, control="choice", choices=["DNS", "URL", "OID", "X500"])
    if rule is None:
        return field
    return dict(
        field, control="json" if rule in (_context, _normal, _networks) else "text"
    )


def convert_input(module, operation, key, value):
    """Called after ordinary control conversion in the isolated stdlib worker."""
    rule = _rule(module, operation, key)
    return rule(value) if rule else value

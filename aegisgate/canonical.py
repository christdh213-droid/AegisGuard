"""Strict JSON parsing and RFC 8785 transport serialization."""
import json
import math
import re
from decimal import Decimal, InvalidOperation
import rfc8785

MAX_SAFE_INTEGER = 2**53 - 1

class CanonicalError(ValueError):
    pass

def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise CanonicalError("duplicate JSON member")
        result[key] = value
    return result

def _integer(value):
    number = int(value)
    if abs(number) > MAX_SAFE_INTEGER:
        raise CanonicalError("integer outside interoperable range")
    return number

def _float(value):
    number = float(value)
    if not math.isfinite(number) or abs(Decimal(value)) > MAX_SAFE_INTEGER:
        raise CanonicalError("unsafe JSON float")
    if number == 0 and Decimal(value) != 0:
        raise CanonicalError("JSON float underflow")
    return number

def _constant(value):
    raise CanonicalError("nonfinite JSON constant")

def _unicode(value):
    if isinstance(value, str):
        try:
            value.encode("utf-8", errors="strict")
        except UnicodeError as exc:
            raise CanonicalError("invalid Unicode") from exc
    elif isinstance(value, dict):
        for key, item in value.items():
            _unicode(key)
            _unicode(item)
    elif isinstance(value, list):
        for item in value:
            _unicode(item)

def canonicalize(body: bytes) -> tuple[dict, bytes]:
    try:
        parsed = json.loads(body.decode("utf-8", errors="strict"), object_pairs_hook=_pairs,
                            parse_int=_integer, parse_float=_float, parse_constant=_constant)
        if not isinstance(parsed, dict):
            raise CanonicalError("JSON object required")
        _unicode(parsed)
        return parsed, rfc8785.dumps(parsed)
    except (UnicodeError, ValueError, InvalidOperation, rfc8785.CanonicalizationError, RecursionError) as exc:
        raise CanonicalError("invalid canonical JSON") from exc

def amount_minor(args: dict) -> int:
    """Integers are minor units; decimal strings are major monetary units."""
    value = args.get("amount")
    if value is None:
        return 0
    if isinstance(value, bool):
        raise CanonicalError("amount must be a decimal string or integer minor units")
    if isinstance(value, int):
        result = value
    elif isinstance(value, str) and re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", value):
        try:
            result = int(Decimal(value) * 100)
        except (InvalidOperation, ValueError, OverflowError) as exc:
            raise CanonicalError("invalid monetary amount") from exc
    else:
        raise CanonicalError("amount must be a decimal string with at most two places or integer minor units")
    if result <= 0 or result > MAX_SAFE_INTEGER:
        raise CanonicalError("amount outside positive interoperable range")
    return result

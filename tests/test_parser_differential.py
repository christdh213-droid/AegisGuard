"""Generated nested JSON must retain the same meaning after transport canonicalization."""
import json

import pytest
import rfc8785
from hypothesis import given, strategies as st

from aegisgate.canonical import CanonicalError, MAX_SAFE_INTEGER, canonicalize


text = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=12)
scalar = st.one_of(st.none(), st.booleans(), st.integers(-MAX_SAFE_INTEGER, MAX_SAFE_INTEGER),
                   st.floats(-1e6, 1e6, allow_nan=False, allow_infinity=False, allow_subnormal=False), text)
nested = st.recursive(scalar, lambda children: st.one_of(
    st.lists(children, max_size=4), st.dictionaries(text, children, max_size=4)), max_leaves=20)


@given(st.dictionaries(text, nested, max_size=5))
def test_nested_parser_semantics_match_rfc8785_and_downstream_json(value):
    wire = json.dumps(value, ensure_ascii=True, separators=(", ", ": ")).encode("ascii")
    parsed, canonical = canonicalize(wire)
    assert parsed == json.loads(wire)
    assert canonical == rfc8785.dumps(parsed)
    assert json.loads(canonical) == parsed
    assert canonicalize(canonical) == (parsed, canonical)


@pytest.mark.parametrize("wire", [
    b'{"a":1,"\\u0061":2}',
    b'{"nested":[{"\\u0061":1,"a":2}]}',
    b'{"nested":{"n":-9007199254740992}}',
    b'{"nested":[9007199254740992]}',
])
def test_escaped_member_and_nested_integer_differentials_fail_closed(wire):
    with pytest.raises(CanonicalError):
        canonicalize(wire)

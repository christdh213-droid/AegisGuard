"""Real Biscuit authority tokens and offline attenuation."""
from dataclasses import dataclass
from datetime import timedelta
import time
import uuid
from biscuit_auth import (Algorithm, AuthorizerBuilder, Biscuit, BiscuitBuilder,
                          BlockBuilder, Check, Fact, PrivateKey, PublicKey, Rule)

class CapabilityError(ValueError):
    pass

@dataclass(frozen=True)
class CapabilityIdentity:
    requester_id: str
    lineage_id: str
    cap_minor: int

def _key(value, cls):
    if isinstance(value, cls):
        return value
    if isinstance(value, str):
        if value.startswith("ed25519"):
            return cls(value)
        value = bytes.fromhex(value.strip())
    return cls.from_bytes(value, Algorithm.Ed25519)

def _natural(value, label):
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 2**53 - 1:
        raise CapabilityError(f"invalid {label}")
    return value

def mint(root_private, requester_id, tools, cap_minor=100000, ttl=300, payee=None) -> str:
    try:
        if not isinstance(requester_id, str) or not requester_id:
            raise CapabilityError("requester is required")
        cap_minor = _natural(cap_minor, "cap")
        ttl = _natural(ttl, "ttl")
        if ttl > 900:
            raise CapabilityError("ttl must be at most 900 seconds")
        if isinstance(tools, str):
            raise CapabilityError("tools must be a sequence")
        tools = list(tools)
        if not tools or any(not isinstance(t, str) or not t for t in tools):
            raise CapabilityError("at least one named tool is required")
        builder = BiscuitBuilder()
        for name, value in [("requester", requester_id), ("lineage_id", str(uuid.uuid4())),
                            ("cap", cap_minor), ("expiration", int(time.time()) + ttl)]:
            builder.add_fact(Fact(f"{name}({{value}})", {"value": value}))
        for tool in set(tools):
            builder.add_fact(Fact("allowed_tool({value})", {"value": tool}))
        builder.add_check(Check("check if request_time($now), expiration($end), $now < $end trusting authority"))
        if payee is not None:
            if not isinstance(payee, str) or not payee:
                raise CapabilityError("payee must be a nonempty string")
            builder.add_fact(Fact("payee({value})", {"value": payee}))
            builder.add_check(Check("check if request_payment(false) trusting authority or request_payment(true), request_recipient($r), payee($r) trusting authority"))
        return builder.build(_key(root_private, PrivateKey)).to_base64()
    except CapabilityError:
        raise
    except Exception as exc:
        raise CapabilityError("cannot mint capability") from exc

def verify(root_public, token, tool, amount_minor, recipient=None, now=None) -> CapabilityIdentity:
    try:
        _natural(amount_minor, "amount")
        if not isinstance(tool, str) or not tool:
            raise CapabilityError("tool is required")
        timestamp = int(time.time()) if now is None else _natural(now, "time")
        biscuit = Biscuit.from_base64(token, _key(root_public, PublicKey))
        builder = AuthorizerBuilder()
        limits = builder.limits()
        limits.max_time = timedelta(milliseconds=100)
        builder.set_limits(limits)
        for name, value in [("request_tool", tool), ("request_amount", amount_minor), ("request_time", timestamp)]:
            builder.add_fact(Fact(f"{name}({{value}})", {"value": value}))
        builder.add_fact(Fact("request_payment({value})", {"value": tool in {"send_money", "schedule_transaction", "update_scheduled_transaction"}}))
        if recipient is not None:
            if not isinstance(recipient, str):
                raise CapabilityError("invalid recipient")
            builder.add_fact(Fact("request_recipient({value})", {"value": recipient}))
        builder.add_code("check if request_tool($t), allowed_tool($t) trusting authority; check if request_amount($n), cap($c), $n <= $c trusting authority; check if request_time($now), expiration($end), $now < $end trusting authority; allow if true;")
        authorizer = builder.build(biscuit)
        authorizer.authorize()
        facts = authorizer.query(Rule("identity($r, $l, $c) <- requester($r), lineage_id($l), cap($c) trusting authority"))
        if len(facts) != 1:
            raise CapabilityError("ambiguous authority identity")
        requester, lineage, cap = facts[0].terms
        if not isinstance(requester, str) or not isinstance(lineage, str):
            raise CapabilityError("invalid authority identity")
        uuid.UUID(lineage)
        return CapabilityIdentity(requester, lineage, _natural(cap, "cap"))
    except CapabilityError:
        raise
    except Exception as exc:
        raise CapabilityError("capability authorization failed") from exc

def attenuate(token, public, tools=None, cap_minor=None) -> str:
    try:
        block = BlockBuilder()
        if tools is not None:
            if isinstance(tools, str):
                raise CapabilityError("tools must be a sequence")
            tools = list(tools)
            if not tools or any(not isinstance(t, str) or not t for t in tools):
                raise CapabilityError("at least one tool required")
            alternatives = " or ".join("request_tool({tool" + str(i) + "}) trusting authority" for i in range(len(tools)))
            block.add_check(Check("check if " + alternatives, {"tool" + str(i): t for i, t in enumerate(tools)}))
        if cap_minor is not None:
            block.add_check(Check("check if request_amount($n), $n <= {cap} trusting authority", {"cap": _natural(cap_minor, "cap")}))
        return Biscuit.from_base64(token, _key(public, PublicKey)).append(block).to_base64()
    except CapabilityError:
        raise
    except Exception as exc:
        raise CapabilityError("cannot attenuate capability") from exc

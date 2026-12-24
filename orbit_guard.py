"""Orbit Guard — policy-gated agent payments on Stellar.

An AI agent should never hold an unrestricted wallet. Orbit Guard sits
between the agent and the chain: every payment request is checked against
an explicit policy (allowlisted recipients, per-transaction and daily caps,
a required purpose memo) and only then signed and submitted. Every decision
— allowed or refused — is written to an append-only audit log containing
public data only.

Demo mode generates throwaway Stellar *testnet* accounts in memory, funds
them via Friendbot, runs one allowed payment and one refused payment, and
prints the on-chain transaction hash. No secret key is ever printed,
stored, or logged.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.request
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

HORIZON_TESTNET = "https://horizon-testnet.stellar.org"
FRIENDBOT = "https://friendbot.stellar.org"
EXPLORER = "https://stellar.expert/explorer/testnet/tx/"


@dataclass
class Policy:
    """The spending rules an agent operates under."""

    allowlist: set[str] = field(default_factory=set)  # recipient public keys
    per_tx_cap: Decimal = Decimal("10")              # XLM
    daily_cap: Decimal = Decimal("25")               # XLM per UTC day
    require_purpose: bool = True


@dataclass
class PaymentRequest:
    recipient: str
    amount: Decimal
    purpose: str = ""


@dataclass
class Decision:
    allowed: bool
    reasons: list[str]


def evaluate(policy: Policy, request: PaymentRequest,
             spent_today: Decimal) -> Decision:
    """Pure policy check — no network, fully unit-testable."""
    reasons: list[str] = []
    if request.amount <= 0:
        reasons.append("amount must be positive")
    if request.recipient not in policy.allowlist:
        reasons.append("recipient is not on the allowlist")
    if request.amount > policy.per_tx_cap:
        reasons.append(
            f"amount {request.amount} XLM exceeds per-transaction cap "
            f"{policy.per_tx_cap} XLM")
    if spent_today + request.amount > policy.daily_cap:
        reasons.append(
            f"daily cap {policy.daily_cap} XLM would be exceeded "
            f"(already spent {spent_today} XLM today)")
    if policy.require_purpose and not request.purpose.strip():
        reasons.append("a purpose memo is required")
    return Decision(allowed=not reasons, reasons=reasons)


def _memo_text(purpose: str) -> str:
    """Stellar text memos are capped at 28 bytes; hash long purposes."""
    raw = purpose.encode()
    if len(raw) <= 28:
        return purpose
    return "sha256:" + hashlib.sha256(raw).hexdigest()[:21]


def audit(log_path: Path, entry: dict) -> None:
    entry = {"ts": int(time.time()), **entry}
    with log_path.open("a") as fh:
        fh.write(json.dumps(entry) + "\n")


def spent_today(log_path: Path, agent: str) -> Decimal:
    if not log_path.exists():
        return Decimal("0")
    today = time.strftime("%Y-%m-%d", time.gmtime())
    total = Decimal("0")
    for line in log_path.read_text().splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if (e.get("agent") == agent and e.get("allowed")
                and time.strftime("%Y-%m-%d", time.gmtime(e["ts"])) == today):
            total += Decimal(str(e["amount"]))
    return total


def _friendbot(public_key: str) -> None:
    req = urllib.request.Request(
        f"{FRIENDBOT}?addr={public_key}",
        headers={"User-Agent": "orbit-guard/0.1 (stellar testnet demo)"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        resp.read()


def submit_payment(agent_secret: str, request: PaymentRequest) -> dict:
    """Sign and submit one payment on Stellar testnet. Returns tx info."""
    from stellar_sdk import (Asset, Keypair, Network, Server,
                             TransactionBuilder)

    server = Server(HORIZON_TESTNET)
    agent = Keypair.from_secret(agent_secret)
    account = server.load_account(agent.public_key)
    tx = (
        TransactionBuilder(account, Network.TESTNET_NETWORK_PASSPHRASE,
                           base_fee=100)
        .append_payment_op(request.recipient, Asset.native(),
                           str(request.amount))
        .add_text_memo(_memo_text(request.purpose))
        .set_timeout(60)
        .build()
    )
    tx.sign(agent)
    result = server.submit_transaction(tx)
    return {"hash": result["hash"], "ledger": result["ledger"],
            "explorer": EXPLORER + result["hash"]}


def run_demo(amount: str = "5", purpose: str = "agent API credits",
             log_path: Path = Path("audit.jsonl")) -> dict:
    """End-to-end testnet demo with ephemeral, in-memory-only accounts."""
    from stellar_sdk import Keypair

    agent = Keypair.random()    # secret stays in this process only
    vendor = Keypair.random()
    print(f"agent  (public): {agent.public_key}")
    print(f"vendor (public): {vendor.public_key}")
    print("funding both accounts via Friendbot (testnet)…")
    _friendbot(agent.public_key)
    _friendbot(vendor.public_key)

    policy = Policy(allowlist={vendor.public_key})
    outcomes = {}

    # 1) A payment inside policy -> submitted on-chain.
    req = PaymentRequest(vendor.public_key, Decimal(amount), purpose)
    decision = evaluate(policy, req, spent_today(log_path, agent.public_key))
    entry = {"agent": agent.public_key, "recipient": req.recipient,
             "amount": str(req.amount), "purpose": req.purpose,
             "allowed": decision.allowed, "reasons": decision.reasons}
    if decision.allowed:
        entry.update(submit_payment(agent.secret, req))
        print(f"ALLOWED  {req.amount} XLM -> vendor  tx {entry['hash']}")
        print(f"         {entry['explorer']}")
    else:
        print(f"REFUSED  {req.amount} XLM: {'; '.join(decision.reasons)}")
    audit(log_path, entry)
    outcomes["allowed_payment"] = entry

    # 2) A payment over the per-transaction cap -> refused, never signed.
    big = PaymentRequest(vendor.public_key, Decimal("500"),
                         "agent tries to overspend")
    decision = evaluate(policy, big, spent_today(log_path, agent.public_key))
    entry = {"agent": agent.public_key, "recipient": big.recipient,
             "amount": str(big.amount), "purpose": big.purpose,
             "allowed": decision.allowed, "reasons": decision.reasons}
    audit(log_path, entry)
    print(f"REFUSED  {big.amount} XLM: {'; '.join(decision.reasons)}")
    outcomes["refused_payment"] = entry
    return outcomes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    demo = sub.add_parser("demo", help="run the Stellar testnet demo")
    demo.add_argument("--amount", default="5", help="XLM to pay (default 5)")
    demo.add_argument("--purpose", default="agent API credits")
    demo.add_argument("--log", default="audit.jsonl")
    args = parser.parse_args(argv)
    if args.cmd == "demo":
        run_demo(args.amount, args.purpose, Path(args.log))
    return 0


if __name__ == "__main__":
    sys.exit(main())

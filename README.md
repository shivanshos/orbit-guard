# Orbit Guard — policy-gated agent payments on Stellar

AI agents are starting to spend money: API credits, compute, data, other
agents' services. Handing an agent an unrestricted wallet is how a prompt
injection becomes a drained account. **Orbit Guard** is the control layer
between the agent and the chain.

Every payment request is checked against an explicit policy before anything
is signed:

- **Allowlist** — the agent can only pay recipients you approved.
- **Per-transaction cap** — no single payment can exceed the limit.
- **Daily cap** — total spend per UTC day is bounded, tracked from the
  audit log.
- **Purpose memo required** — every payment carries a human-readable
  reason, written on-chain as the Stellar memo (long purposes are hashed
  to fit the 28-byte memo limit).
- **Append-only audit log** — every decision, allowed *or refused*, is
  recorded with public data only. Refused requests are never signed.

## Run it (Stellar testnet, ~30 seconds)

```bash
pip install -r requirements.txt
python orbit_guard.py demo --amount 5 --purpose "agent API credits"
```

The demo generates throwaway testnet accounts in memory (secret keys are
never printed or stored), funds them via Friendbot, then:

1. pays the allowlisted vendor **on-chain** and prints the transaction
   hash and explorer link;
2. attempts a 500 XLM payment, which the policy **refuses** before signing.

Both decisions land in `audit.jsonl`.

## Verified testnet demo

Run on 2026-12-24:

- Allowed 5 XLM payment, memo `agent API credits`, ledger 6411881:
  [transaction `0e7475c3…95e6ff`](https://stellar.expert/explorer/testnet/tx/0e7475c33c5a5875fac331b3c91e3072cf25e7a10c3dd99a28317b23cf95e6ff)
- Refused 500 XLM overspend before signing for exceeding both caps.
- Full public-account and audit details: [`DEMO-RESULT.md`](DEMO-RESULT.md).

## Tests

```bash
python -m unittest -v
```

The policy engine (`evaluate`) is a pure function with no network access,
so the rules are fully unit-tested: allowlist, both caps, purpose, and
amount validation.

## Why Stellar

Agent payments need to be small, fast, and cheap enough that a memo and an
audit trail on every payment cost nothing worth counting. Stellar's
sub-cent fees and ~5-second finality make per-payment policy checks and
on-chain purpose memos practical instead of aspirational.

## Roadmap

- Soroban contract enforcing the same policy on-chain, so the guard holds
  even if the agent's host is compromised.
- Multi-approver threshold for payments above a second, higher cap.
- Stablecoin (USDC) budgets alongside XLM, with per-vendor sub-caps.

## License

MIT — see [`LICENSE`](LICENSE).

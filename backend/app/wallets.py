import hashlib
from dataclasses import dataclass

CURRENCY = "USD"
SIMULATED = True
WALLET_SPECS = (
    ("main", "Main wallet"),
    ("savings", "Savings wallet"),
)


@dataclass(frozen=True)
class Wallet:
    id: str
    label: str
    currency: str
    simulated: bool
    balance: str

    def to_dict(self, *, include_balance: bool = False) -> dict[str, object]:
        payload: dict[str, object] = {
            "id": self.id,
            "label": self.label,
            "currency": self.currency,
            "simulated": self.simulated,
        }
        if include_balance:
            payload["balance"] = self.balance
        return payload


def wallet_digest(sub: str) -> str:
    if not sub:
        raise ValueError("Subject must not be empty")
    return hashlib.sha256(sub.encode("utf-8")).hexdigest()[:12]


def simulated_balance(sub: str, wallet_id: str) -> str:
    digest = hashlib.sha256(
        f"{sub}:{wallet_id}:balance".encode("utf-8")
    ).hexdigest()
    cents = 1_000 + int(digest[:8], 16) % 5_000_000
    whole, fraction = divmod(cents, 100)
    return f"{whole}.{fraction:02d}"


def wallets_for_sub(sub: str) -> tuple[Wallet, ...]:
    digest = wallet_digest(sub)
    return tuple(
        Wallet(
            id=f"wallet-{digest}-{suffix}",
            label=label,
            currency=CURRENCY,
            simulated=SIMULATED,
            balance=simulated_balance(sub, f"wallet-{digest}-{suffix}"),
        )
        for suffix, label in WALLET_SPECS
    )


def find_wallet(sub: str, wallet_id: str) -> Wallet | None:
    if not isinstance(wallet_id, str):
        return None
    return next(
        (wallet for wallet in wallets_for_sub(sub) if wallet.id == wallet_id),
        None,
    )

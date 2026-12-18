"""Ways to pay online. Each payment company gets one module that implements Provider.

The rest of the code never trusts a browser, a return address or a message that claims to
come from a company. It asks the company itself, with check(), and compares the amount.
To add a real one: write its module, add it to PROVIDERS, and store the restaurant's
credentials encrypted. docs/ARCHITECTURE.md, section 6, has what is known about eSewa and Khalti.
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum


class Outcome(StrEnum):
    WAITING = "waiting"
    PAID = "paid"
    REFUSED = "refused"


@dataclass(frozen=True)
class Started:
    reference: str  # The company's own name for this payment.
    pay_url: str  # Where the customer pays.


@dataclass(frozen=True)
class Checked:
    outcome: Outcome
    amount: Decimal | None = None
    currency: str = ""


class Provider:
    name = ""
    label = ""
    # True when no money moves. Such payments are labelled everywhere and never count as income.
    is_simulated = False

    def is_available(self):
        return True

    def start(self, *, payment_id, payee, amount, currency, return_url) -> Started:
        """Tell the company about the payment. Runs outside any database transaction."""
        raise NotImplementedError

    def check(self, reference) -> Checked:
        """Ask the company what became of it. Runs outside any database transaction."""
        raise NotImplementedError


def get_provider(name):
    from .simulated import SimulatedProvider

    return {SimulatedProvider.name: SimulatedProvider()}.get(name)

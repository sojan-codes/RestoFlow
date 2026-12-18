"""A payment company that does not exist, for trying out the whole path without money.

It behaves like a real one: it has its own records, its own page where the customer pays, and
an answer when asked. So the code around it is the code a real company would use.
"""

from django.conf import settings

from ..models import SimulatedCharge
from . import Checked, Outcome, Provider, Started

_OUTCOMES = {
    SimulatedCharge.Status.WAITING: Outcome.WAITING,
    SimulatedCharge.Status.PAID: Outcome.PAID,
    SimulatedCharge.Status.REFUSED: Outcome.REFUSED,
}


class SimulatedProvider(Provider):
    name = "simulated"
    label = "Simulated QR payment"
    is_simulated = True

    def is_available(self):
        return settings.ALLOW_SIMULATED_PAYMENTS

    def start(self, *, payment_id, payee, amount, currency, return_url):
        charge = SimulatedCharge.objects.create(
            payee=payee, amount=amount, currency=currency, return_url=return_url
        )
        return Started(
            reference=charge.reference,
            pay_url=f"{settings.FRONTEND_URL}/simulated-payment/{charge.reference}",
        )

    def check(self, reference):
        charge = SimulatedCharge.objects.filter(reference=reference).first()
        if charge is None:
            return Checked(Outcome.REFUSED)
        return Checked(_OUTCOMES[charge.status], charge.amount, charge.currency)

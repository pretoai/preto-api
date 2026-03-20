"""Payment provider factory."""

from app.services.payment_providers.base import PaymentProvider


def get_payment_provider(name: str) -> PaymentProvider:
    """Return an instantiated payment provider by name.

    Args:
        name: Provider name — "razorpay" or "stripe".

    Returns:
        PaymentProvider instance.

    Raises:
        ValueError: If provider name is not recognized.
    """
    if name == "razorpay":
        from app.services.payment_providers.razorpay_provider import RazorpayProvider

        return RazorpayProvider()
    elif name == "stripe":
        from app.services.payment_providers.stripe_provider import StripeProvider

        return StripeProvider()
    else:
        raise ValueError(f"Unknown payment provider: {name}")

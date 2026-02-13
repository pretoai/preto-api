"""Stripe setup script for creating products and prices."""

import sys

try:
    import stripe
except ImportError:
    print("Error: stripe package not installed. Run: pip install stripe")
    sys.exit(1)


def setup_stripe_products():
    """
    Create Stripe products and prices for Preto plans.

    Creates:
    - Pro Plan: $49/month
    - Business Plan: $199/month

    Returns product and price IDs to add to .env
    """
    # Initialize Stripe with secret key from environment
    import os

    api_key = os.getenv("STRIPE_SECRET_KEY")
    if not api_key:
        print("Error: STRIPE_SECRET_KEY environment variable not set")
        sys.exit(1)

    stripe.api_key = api_key

    print("🔧 Setting up Stripe products and prices...\n")

    # Create Pro Plan product
    try:
        pro_product = stripe.Product.create(
            name="Preto Pro",
            description="Advanced LLM cost optimization and analytics",
            metadata={
                "plan": "pro",
                "features": "Slack alerts, 5 seats, advanced analytics",
            },
        )
        print(f"✓ Created Pro product: {pro_product.id}")

        # Create Pro price (monthly)
        pro_price = stripe.Price.create(
            product=pro_product.id,
            unit_amount=4900,  # $49.00
            currency="usd",
            recurring={"interval": "month"},
            metadata={"plan": "pro"},
        )
        print(f"✓ Created Pro price: {pro_price.id}")
        print(f"  Amount: ${pro_price.unit_amount / 100}/month\n")

    except stripe.error.StripeError as e:
        print(f"✗ Error creating Pro plan: {e}")

    # Create Business Plan product
    try:
        business_product = stripe.Product.create(
            name="Preto Business",
            description="Enterprise LLM cost optimization",
            metadata={
                "plan": "business",
                "features": "All alerts, 20 seats, custom integrations, priority support",
            },
        )
        print(f"✓ Created Business product: {business_product.id}")

        # Create Business price (monthly)
        business_price = stripe.Price.create(
            product=business_product.id,
            unit_amount=19900,  # $199.00
            currency="usd",
            recurring={"interval": "month"},
            metadata={"plan": "business"},
        )
        print(f"✓ Created Business price: {business_price.id}")
        print(f"  Amount: ${business_price.unit_amount / 100}/month\n")

    except stripe.error.StripeError as e:
        print(f"✗ Error creating Business plan: {e}")

    # Create webhook endpoint
    try:
        webhook = stripe.WebhookEndpoint.create(
            url="https://api.preto.ai/api/v1/billing/webhook",
            enabled_events=[
                "customer.subscription.created",
                "customer.subscription.updated",
                "customer.subscription.deleted",
                "invoice.payment_succeeded",
                "invoice.payment_failed",
            ],
        )
        print(f"✓ Created webhook endpoint: {webhook.id}")
        print(f"  URL: {webhook.url}")
        print(f"  Secret: {webhook.secret}\n")

    except stripe.error.StripeError as e:
        print(f"✗ Error creating webhook: {e}")

    print("\n📋 Add these to your .env file:")
    print(f"STRIPE_PRICE_ID_PRO={pro_price.id}")
    print(f"STRIPE_PRICE_ID_BUSINESS={business_price.id}")
    print(f"STRIPE_WEBHOOK_SECRET={webhook.secret}")
    print("\n✨ Stripe setup complete!")


if __name__ == "__main__":
    setup_stripe_products()

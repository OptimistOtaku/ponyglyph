"""Stripe Payment Link verification for one paid render per Checkout Session."""
import json
import os
import re
from urllib.error import URLError
from urllib.request import Request, urlopen

from settings import studio_setting


def checkout_link():
    url = studio_setting("CHECKOUT_URL")
    link_id = studio_setting("STRIPE_PAYMENT_LINK_ID")
    if (re.fullmatch(r"https://buy\.stripe\.com/[a-zA-Z0-9_]+", url)
            and re.fullmatch(r"plink_[a-zA-Z0-9]+", link_id)
            and os.getenv("STRIPE_SECRET_KEY")):
        return url
    return ""


def verify_checkout(session):
    if not checkout_link() or not isinstance(session, str) or not re.fullmatch(r"cs_(?:test|live)_[a-zA-Z0-9]{16,100}", session):
        return False
    request = Request(
        "https://api.stripe.com/v1/checkout/sessions/" + session,
        headers={"Authorization": "Bearer " + os.environ["STRIPE_SECRET_KEY"]},
    )
    try:
        with urlopen(request, timeout=12) as response:
            receipt = json.load(response)
    except (URLError, OSError, ValueError):
        return False
    return (receipt.get("id") == session and receipt.get("payment_status") == "paid"
            and receipt.get("status") == "complete" and receipt.get("mode") == "payment"
            and receipt.get("payment_link") == studio_setting("STRIPE_PAYMENT_LINK_ID"))


def claim_checkout(data_directory, session):
    receipts = data_directory / "checkout-receipts"
    receipts.mkdir(parents=True, exist_ok=True)
    claim = receipts / session
    try:
        claim.touch(exist_ok=False)
    except FileExistsError:
        return None
    return claim

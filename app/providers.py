"""UK banks, savings providers, investment platforms, pension providers and lenders.

The pot "Provider" and debt "Lender" boxes suggest these names as you type. A provider's logo is
app/static/logos/banks/<key>.png (or .svg), where <key> is its name in lower case with spaces and
punctuation removed ("Trading 212" -> trading212.png). To add a provider, add a line here and,
if you have one, its logo file.
"""

from __future__ import annotations

import re
from typing import NamedTuple


class Provider(NamedTuple):
    name: str
    group: str
    domain: str  # its website, where the logo came from
    aliases: tuple[str, ...] = ()


BANK = "Banks"
SAVINGS = "Savings & building societies"
INVEST = "Investing"
PENSION = "Pensions"
CREDIT = "Credit cards & loans"

PROVIDERS: list[Provider] = [
    # Banks
    Provider("Barclays", BANK, "barclays.co.uk"),
    Provider("Chase", BANK, "chase.co.uk"),
    Provider(
        "Co-operative Bank", BANK, "co-operativebank.co.uk", ("Co-op Bank", "The Co-operative Bank")
    ),
    Provider("Danske Bank", BANK, "danskebank.co.uk"),
    Provider("First Direct", BANK, "firstdirect.com"),
    Provider("Halifax", BANK, "halifax.co.uk"),
    Provider("HSBC", BANK, "hsbc.co.uk"),
    Provider("Bank of Scotland", BANK, "bankofscotland.co.uk"),
    Provider("Kroo", BANK, "kroo.com"),
    Provider("Lloyds", BANK, "lloydsbank.com", ("Lloyds Bank",)),
    Provider("Metro Bank", BANK, "metrobankonline.co.uk"),
    Provider("Monzo", BANK, "monzo.com"),
    Provider("NatWest", BANK, "natwest.com"),
    Provider("Nationwide", BANK, "nationwide.co.uk", ("Nationwide Building Society",)),
    Provider("Revolut", BANK, "revolut.com"),
    Provider("Royal Bank of Scotland", BANK, "rbs.co.uk", ("RBS",)),
    Provider("Santander", BANK, "santander.co.uk"),
    Provider("Starling", BANK, "starlingbank.com", ("Starling Bank",)),
    Provider("TSB", BANK, "tsb.co.uk"),
    Provider("Ulster Bank", BANK, "ulsterbank.co.uk"),
    Provider("Virgin Money", BANK, "virginmoney.com"),
    Provider("Wise", BANK, "wise.com"),
    # Savings & building societies
    Provider("Al Rayan Bank", SAVINGS, "alrayanbank.co.uk"),
    Provider("Aldermore", SAVINGS, "aldermore.co.uk"),
    Provider("Atom Bank", SAVINGS, "atombank.co.uk", ("Atom",)),
    Provider("Charter Savings Bank", SAVINGS, "chartersavingsbank.co.uk"),
    Provider("Chip", SAVINGS, "getchip.uk"),
    Provider("Close Brothers Savings", SAVINGS, "closebrotherssavings.com", ("Close Brothers",)),
    Provider("Coventry Building Society", SAVINGS, "coventrybuildingsociety.co.uk", ("Coventry",)),
    Provider("Cynergy Bank", SAVINGS, "cynergybank.co.uk"),
    Provider("Ford Money", SAVINGS, "fordmoney.co.uk"),
    Provider("Investec", SAVINGS, "investec.com"),
    Provider("Kent Reliance", SAVINGS, "kentreliance.co.uk"),
    Provider("Leeds Building Society", SAVINGS, "leedsbuildingsociety.co.uk"),
    Provider(
        "M&S Bank",
        SAVINGS,
        "bank.marksandspencer.com",
        ("M&S", "Marks & Spencer", "Marks and Spencer", "MS Bank"),
    ),
    Provider("Marcus", SAVINGS, "marcus.co.uk", ("Marcus by Goldman Sachs",)),
    Provider("NS&I", SAVINGS, "nsandi.com", ("National Savings & Investments", "Premium Bonds")),
    Provider("OakNorth", SAVINGS, "oaknorth.co.uk"),
    Provider("Paragon Bank", SAVINGS, "paragonbank.co.uk", ("Paragon",)),
    Provider("Plum", SAVINGS, "withplum.com"),
    Provider("Post Office", SAVINGS, "postoffice.co.uk"),
    Provider("Principality", SAVINGS, "principality.co.uk", ("Principality Building Society",)),
    Provider("Raisin", SAVINGS, "raisin.co.uk", ("Raisin UK",)),
    Provider("Sainsbury's Bank", SAVINGS, "sainsburysbank.co.uk", ("Sainsburys",)),
    Provider("Secure Trust Bank", SAVINGS, "securetrustbank.com"),
    Provider("Shawbrook", SAVINGS, "shawbrook.co.uk", ("Shawbrook Bank",)),
    Provider("Skipton Building Society", SAVINGS, "skipton.co.uk", ("Skipton",)),
    Provider("Tandem", SAVINGS, "tandem.co.uk", ("Tandem Bank",)),
    Provider("Tesco Bank", SAVINGS, "tescobank.com", ("Tesco",)),
    Provider("Yorkshire Building Society", SAVINGS, "ybs.co.uk", ("YBS", "Yorkshire")),
    Provider("Zopa", SAVINGS, "zopa.com"),
    # Investing
    Provider("AJ Bell", INVEST, "ajbell.co.uk"),
    Provider("Charles Stanley", INVEST, "charles-stanley.co.uk"),
    Provider("eToro", INVEST, "etoro.com"),
    Provider("Fidelity", INVEST, "fidelity.co.uk"),
    Provider("Freetrade", INVEST, "freetrade.io"),
    Provider("Hargreaves Lansdown", INVEST, "hl.co.uk", ("HL",)),
    Provider("Interactive Investor", INVEST, "ii.co.uk", ("ii",)),
    Provider("InvestEngine", INVEST, "investengine.com"),
    Provider("Lightyear", INVEST, "lightyear.com"),
    Provider("Moneybox", INVEST, "moneyboxapp.com"),
    Provider("Moneyfarm", INVEST, "moneyfarm.com"),
    Provider("Nutmeg", INVEST, "nutmeg.com"),
    Provider("Trading 212", INVEST, "trading212.com", ("Trading212", "T212")),
    Provider("Vanguard", INVEST, "vanguardinvestor.co.uk"),
    Provider("Wealthify", INVEST, "wealthify.com"),
    # Pensions
    Provider("Aegon", PENSION, "aegon.co.uk"),
    Provider("Aviva", PENSION, "aviva.co.uk"),
    Provider("Legal & General", PENSION, "legalandgeneral.com", ("L&G", "Legal and General")),
    Provider("Nest", PENSION, "nestpensions.org.uk", ("NEST Pensions",)),
    Provider("Penfold", PENSION, "getpenfold.com"),
    Provider("PensionBee", PENSION, "pensionbee.com"),
    Provider("Royal London", PENSION, "royallondon.com"),
    Provider("Scottish Widows", PENSION, "scottishwidows.co.uk"),
    Provider("Standard Life", PENSION, "standardlife.co.uk"),
    Provider("The People's Pension", PENSION, "thepeoplespension.co.uk", ("Peoples Pension",)),
    # Credit cards & loans
    Provider("American Express", CREDIT, "americanexpress.com", ("Amex",)),
    Provider("Aqua", CREDIT, "aquacard.co.uk"),
    Provider("Barclaycard", CREDIT, "barclaycard.co.uk"),
    Provider("Capital One", CREDIT, "capitalone.co.uk"),
    Provider("Klarna", CREDIT, "klarna.com"),
    Provider("MBNA", CREDIT, "mbna.co.uk"),
    Provider("Novuna", CREDIT, "novuna.co.uk"),
    Provider("PayPal", CREDIT, "paypal.com"),
    Provider("Vanquis", CREDIT, "vanquis.co.uk"),
]


def key(name: str) -> str:
    """'Trading 212' -> 'trading212': how names are matched and logo files are named."""
    return re.sub(r"[^a-z0-9]", "", name.lower())


BY_KEY: dict[str, Provider] = {}
for _p in PROVIDERS:
    for _n in (_p.name, *_p.aliases):
        BY_KEY.setdefault(key(_n), _p)


def find(name: str | None) -> Provider | None:
    """The listed provider this name means, ignoring case, spacing, punctuation and aliases."""
    return BY_KEY.get(key(name)) if name else None


def parse(value: str, current: str | None, label: str, errors: list[str]) -> str:
    """A provider typed into a form, as its listed name. Names not on the list are refused,
    except the one already saved, so older entries can still be edited."""
    if not value:
        return ""
    provider = find(value)
    if provider:
        return provider.name
    if current and value == current:
        return value
    errors.append(f"{label}: choose one from the list")
    return value

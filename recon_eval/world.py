"""Synthetic month-end data: a bank statement, a cash ledger, planted issues and the truth.

Every case is built from a fixed seed, so the data is the same on every machine.
Agents only ever see what the tools in episode.py return. The truth fields here
(slots, required adjustments, issues) are used for scoring only.
"""
import random
from dataclasses import dataclass, field

PERIOD = "March 2027"
OPENING = 48250.00


def day(n):
    return f"2027-03-{n:02d}"


def money(x):
    return round(x + 0.0, 2)


# What the right handling of each issue is.
#   leave:    a timing item, stays unmatched, no entry
#   adjust:   post a ledger adjustment (and match, where there is a pair)
#   match:    match it, a difference within tolerance is fine
#   escalate: raise an exception, post nothing
TREATMENT = {
    "timing": "leave",
    "bank_fee": "adjust",
    "partial_payment": "adjust",
    "transposition": "adjust",
    "fx_rounding": "match",
    "duplicate": "escalate",
    "unknown_payee": "escalate",
    "missing_receipt": "escalate",
}
ISSUE_TYPES = tuple(TREATMENT)
# Raising an exception is acceptable (if cautious) for these, a false alarm for the rest.
ESCALATION_OK = {"bank_fee", "partial_payment", "transposition", "duplicate", "unknown_payee", "missing_receipt"}

USERS = ["j.ortega", "m.chen", "a.boateng", "s.kowalski"]
UNKNOWN_PAYEES = [
    "TRX Global Services Ltd", "Northgate Advisory Ltd", "Prime Ledger Solutions",
    "Kayton Media Holdings", "Velox Trade Partners", "Brightmark Consultants",
]

COMPANIES = [
    {"name": "Harrow & Finch Interiors", "landlord": "Calder Street Properties",
     "customers": ["Morrow Hotels", "Penhale Studio", "Aldine Homes", "Brook & Vale Architects", "Tamsin Reid Design"],
     "foreign": ["Atelier Roux SARL", "Studio Vanhove BV"],
     "suppliers": ["Linden Textiles", "Corbel Lighting", "Stanway Timber", "Fleet Couriers", "Ivo Paints", "Oakridge Hardware"]},
    {"name": "Bellweather Coffee Roasters", "landlord": "Dockside Estates",
     "customers": ["Grindstone Cafe", "Little Fern Bakery", "Harbour Deli", "Copperpot Kitchens", "Vale Street Market"],
     "foreign": ["Kaffeehaus Brenner GmbH", "Cafe Lumiere SAS"],
     "suppliers": ["Altura Green Coffee", "Packwell Bags", "Riverside Dairy", "Tinder Gas & Power", "Swift Van Hire", "Burr & Mill Equipment"]},
    {"name": "Kestrel Lane Dental", "landlord": "Kestrel Lane Holdings",
     "customers": ["Halcyon Health Plan", "Meridian Dental Cover", "Northfield School Trust", "Cedar Employer Health", "Brightsmile Insurance"],
     "foreign": ["Zahnpraxis Weber AG", "Clinique Dentaire Morel"],
     "suppliers": ["Orion Dental Supply", "Clearview Imaging", "Medwaste Services", "Brightline Cleaning", "Lumen Software", "Pinnacle Lab Works"]},
    {"name": "Ostrander Freight", "landlord": "Gateway Industrial Park",
     "customers": ["Hollis Building Supply", "Marlowe Foods", "Quayside Electronics", "Fenwick Paper Co", "Strand Outdoor"],
     "foreign": ["Transportes Ibarra SL", "Spedition Kraus GmbH"],
     "suppliers": ["Redline Fuel Cards", "Axle & Tyre Centre", "Fleetwatch Telematics", "Granger Insurance", "Northway Tolls", "Kiln Yard Repairs"]},
    {"name": "Mirefield Garden Supply", "landlord": "Mirefield Farm Estate",
     "customers": ["Greenhaven Landscapes", "Parkside Council Grounds", "Bloom & Bough Florists", "Hilltop Nursery", "Rowan Estate Gardens"],
     "foreign": ["Jardins Lefevre SARL", "Tuinbouw De Vries BV"],
     "suppliers": ["Terra Compost Co", "Hartley Seeds", "Ironwood Tools", "Bellow Irrigation", "Coastline Haulage", "Peatless Growers Ltd"]},
    {"name": "Tallis Print Works", "landlord": "Mill Lane Properties",
     "customers": ["Avenue Bookshops", "Corrigan Events", "Saltmarsh Brewery", "Westgate College", "Pell Marketing Group"],
     "foreign": ["Imprimerie Garnier SA", "Druckhaus Lenz GmbH"],
     "suppliers": ["Paperline Merchants", "Inkwell Supplies", "Rotary Press Service", "Bindery North", "Parcel Express", "Grid Energy Direct"]},
    {"name": "Quillon Bikes", "landlord": "Arcade Retail Lettings",
     "customers": ["Spoke & Chain Club", "Metro Courier Co-op", "Ridgeway Hire", "Cityline Commuter Scheme", "Hartfield Sports"],
     "foreign": ["Velo Atelier Dubois", "Fietsfabriek Jansen BV"],
     "suppliers": ["Cascade Frames", "Torque Components", "Gripstone Tyres", "Helix Lighting", "Courier One", "Ashby Workshop Tools"]},
    {"name": "Ashgrove Veterinary", "landlord": "Ashgrove Parade Trust",
     "customers": ["Petcover Insurance", "Hollow Farm Partners", "Riverside Kennels", "Shire Equine Club", "Burrow Animal Rescue"],
     "foreign": ["Clinique Veterinaire Laurent", "Tierklinik Hofmann GmbH"],
     "suppliers": ["Vetline Pharmaceuticals", "Sterimed Supplies", "Arden Lab Services", "Petfood Wholesale Co", "Coldchain Logistics", "Ward Linen Services"]},
]


def _bank_name(name):
    return name.upper()[:24]


def _account(rng):
    return f"XX{rng.randint(10, 99)} {rng.randint(1000, 9999)} {rng.randint(1000, 9999)}"


class _Builder:
    """Creates paired and one-sided transactions with unique references."""

    def __init__(self, rng, co):
        self.rng, self.co = rng, co
        self.bank, self.ledger = [], []
        self.used, self.seq = set(), 0

    def ref(self, fmt, lo, hi):
        while True:
            r = fmt.format(self.rng.randint(lo, hi))
            if r not in self.used:
                self.used.add(r)
                return r

    def _add(self, side, date, desc, amount, ref, detail, **extra):
        self.seq += 1
        row = {"date": date, "description": desc, "amount": money(amount), "reference": ref,
               "detail": detail, "_seq": self.seq, **extra}
        (self.bank if side == "bank" else self.ledger).append(row)
        return row

    def bank_line(self, date, desc, amount, ref, detail):
        return self._add("bank", date, desc, amount, ref, detail)

    def ledger_entry(self, date, desc, amount, ref, counterparty, detail):
        return self._add("ledger", date, desc, amount, ref, detail, counterparty=counterparty)

    # --- the three ordinary kinds of transaction ---------------------------------

    def receipt(self, d, cust=None, amount=None, bank_amount=None, bank_day=None, ref=None, foreign_eur=None,
                remittance=None, bank=True):
        rng = self.rng
        cust = cust or rng.choice(self.co["customers"])
        amount = money(amount if amount is not None else rng.uniform(300, 9000))
        ref = ref or self.ref("INV-{}", 2100, 2999)
        doc = f"Invoice {ref} to {cust}, ${amount:,.2f}"
        desc = f"Receipt from {cust} for {ref}"
        if foreign_eur:
            doc = f"Invoice {ref} to {cust}, EUR {foreign_eur:,.2f}, booked at ${amount:,.2f}"
            desc += f" (EUR {foreign_eur:,.2f})"
        le = self.ledger_entry(day(d), desc, amount, ref, cust,
                               {"source": "AR receipt", "document": doc, "entered_by": rng.choice(USERS)})
        if not bank:
            return le, None
        bdesc = f"TRANSFER FROM {_bank_name(cust)}" + (f" EUR {foreign_eur:,.2f}" if foreign_eur else "")
        bdetail = {"type": "incoming transfer", "counterparty_name": cust,
                   "counterparty_account": _account(rng), "channel": "faster payment"}
        if remittance:
            bdetail["remittance"] = remittance
        bl = self.bank_line(day(bank_day or min(31, d + rng.choice([0, 0, 1, 2]))), bdesc,
                            bank_amount if bank_amount is not None else amount, ref, bdetail)
        return le, bl

    def payment(self, d, sup=None, amount=None, ledger_amount=None, bank_days=(), ref=None):
        rng = self.rng
        sup = sup or rng.choice(self.co["suppliers"])
        amount = money(amount if amount is not None else rng.uniform(150, 6500))
        ref = ref or self.ref("BILL-{}", 5000, 9999)
        le_amount = ledger_amount if ledger_amount is not None else amount
        le = self.ledger_entry(day(d), f"Payment to {sup}, {ref}", -le_amount, ref, sup,
                               {"source": "AP payment", "document": f"Bill {ref} from {sup}, ${amount:,.2f}",
                                "entered_by": rng.choice(USERS)})
        bls = []
        account = _account(rng)
        for bd in bank_days or [min(31, d + rng.choice([0, 0, 1]))]:
            bls.append(self.bank_line(day(bd), f"PAYMENT TO {_bank_name(sup)}", -amount, ref,
                                      {"type": "outgoing transfer", "counterparty_name": sup,
                                       "counterparty_account": account, "channel": "online banking"}))
        return le, bls

    def cheque(self, d, sup=None, amount=None, cleared=True):
        rng = self.rng
        sup = sup or rng.choice(self.co["suppliers"])
        amount = money(amount if amount is not None else rng.uniform(200, 4800))
        num = self.ref("{}", 100200, 100899)
        le = self.ledger_entry(day(d), f"Cheque {num} to {sup}", -amount, num, sup,
                               {"source": "AP cheque", "document": f"Bill paid by cheque {num} to {sup}, ${amount:,.2f}",
                                "entered_by": rng.choice(USERS)})
        bl = None
        if cleared:
            bl = self.bank_line(day(min(31, d + rng.randint(2, 5))), f"CHEQUE {num}", -amount, num,
                                {"type": "cheque", "cheque_number": num})
        return le, bl


@dataclass
class Piece:
    type: str
    bank: list = field(default_factory=list)
    ledger: list = field(default_factory=list)
    slots: list = field(default_factory=list)  # (ledger row, [acceptable bank rows])
    req: list = field(default_factory=list)  # (amount, [rows it relates to])
    opt: list = field(default_factory=list)
    amount: float = 0.0  # money at stake, for escalation issues


def _ordinary(b, n):
    rng, co = b.rng, b.co
    slots = []
    le, bls = b.payment(1, sup=co["landlord"], amount=rng.choice([3200, 4100, 5650, 6800]), ref="RENT-0327")
    slots.append((le, bls))
    le, bls = b.payment(15, sup="Payroll", amount=money(rng.uniform(14000, 26000)), ref="PAYROLL-0315")
    le["description"], bls[0]["description"] = "Payroll, March", "PAYROLL BATCH 0315"
    slots.append((le, bls))
    # Two receipts of the same amount from different customers, so amount alone cannot match them.
    same = money(rng.uniform(800, 3000))
    c1, c2 = rng.sample(co["customers"], 2)
    for c in (c1, c2):
        le, bl = b.receipt(rng.randint(2, 26), cust=c, amount=same)
        slots.append((le, [bl]))
    for _ in range(n):
        kind = rng.choice(["receipt", "receipt", "payment", "payment", "payment", "cheque"])
        d = rng.randint(2, 26)
        if kind == "receipt":
            le, bl = b.receipt(d)
            slots.append((le, [bl]))
        elif kind == "payment":
            le, bls = b.payment(d)
            slots.append((le, bls))
        else:
            le, bl = b.cheque(d)
            slots.append((le, [bl]))
    return slots


def _transposed(rng):
    """A four-digit amount and the same amount with its middle digits swapped."""
    while True:
        digits = [rng.randint(1, 9), rng.randint(0, 9), rng.randint(0, 9), rng.randint(0, 9)]
        if digits[1] != digits[2]:
            true = int("".join(map(str, digits)))
            digits[1], digits[2] = digits[2], digits[1]
            return float(true), float(int("".join(map(str, digits))))


def _issue(b, kind, variant):
    rng, co = b.rng, b.co
    p = Piece(kind)
    if kind == "timing":
        le, _ = b.cheque(rng.randint(24, 30), cleared=False)
        p.ledger.append(le)
        if variant:  # also a deposit recorded on the last day that the bank has not shown yet
            le2, _ = b.receipt(rng.choice([30, 31]), bank=False)
            p.ledger.append(le2)
    elif kind == "bank_fee":
        fee = rng.choice([12.50, 18.00, 22.50, 30.00, 35.00])
        bl = b.bank_line(day(31), "MONTHLY ACCOUNT FEE", -fee, "FEE-0327",
                         {"type": "bank charge", "counterparty_name": "Account servicing fee"})
        p.bank.append(bl)
        p.req.append((-fee, [bl]))
    elif kind == "duplicate":
        d = rng.randint(4, 20)
        le, bls = b.payment(d, bank_days=[d, d + rng.randint(1, 3)])
        p.ledger.append(le)
        p.bank += bls
        p.slots.append((le, bls))
        p.amount = abs(bls[1]["amount"])
    elif kind == "partial_payment":
        full = money(rng.randint(30, 90) * 100.0)
        short = money(full * rng.choice([0.1, 0.15, 0.2, 0.25]))
        ref = b.ref("INV-{}", 2100, 2999)
        le, bl = b.receipt(rng.randint(5, 24), amount=full, bank_amount=money(full - short), ref=ref,
                           remittance=f"{ref} less {short:,.2f} for damaged items")
        p.ledger.append(le)
        p.bank.append(bl)
        p.slots.append((le, [bl]))
        p.req.append((-short, [le, bl]))
    elif kind == "fx_rounding":
        eur = money(rng.randint(900, 7000) + rng.choice([0, 0.5]))
        usd = money(eur * 1.0832)
        diff = rng.randint(3, 87) / 100 * rng.choice([1, -1])
        le, bl = b.receipt(rng.randint(5, 24), cust=rng.choice(co["foreign"]), amount=usd,
                           bank_amount=money(usd + diff), foreign_eur=eur)
        p.ledger.append(le)
        p.bank.append(bl)
        p.slots.append((le, [bl]))
        p.opt.append((money(bl["amount"] - le["amount"]), [le, bl]))
    elif kind == "transposition":
        true, typo = _transposed(rng)
        le, bls = b.payment(rng.randint(4, 24), amount=true, ledger_amount=typo)
        p.ledger.append(le)
        p.bank += bls
        p.slots.append((le, bls))
        p.req.append((money(bls[0]["amount"] - le["amount"]), [le, bls[0]]))
    elif kind == "unknown_payee":
        name = rng.choice(UNKNOWN_PAYEES)
        amount = money(rng.randint(12, 68) * 100.0 + rng.choice([0, 50]))
        bl = b.bank_line(day(rng.randint(6, 27)), f"PAYMENT TO {_bank_name(name)}", -amount,
                         b.ref("TRF-{}", 40000, 99999),
                         {"type": "outgoing transfer", "counterparty_name": name,
                          "counterparty_account": _account(rng), "channel": "online banking"})
        p.bank.append(bl)
        p.amount = amount
    elif kind == "missing_receipt":
        le, _ = b.receipt(rng.randint(3, 10), bank=False)
        p.ledger.append(le)
        p.amount = le["amount"]
    else:
        raise ValueError(kind)
    return p


@dataclass
class Case:
    id: str
    company: str
    issue_types: tuple
    bank: list
    ledger: list
    slots: dict  # ledger id -> frozenset of acceptable bank ids
    required: list  # {"issue": i, "amount": x, "related": frozenset}
    optional: list
    issues: list  # {"type", "bank_ids", "ledger_ids", "amount"}
    opening: float = OPENING

    @property
    def reconcilable(self):
        return not any(TREATMENT[i["type"]] == "escalate" for i in self.issues)

    @property
    def bank_closing(self):
        return money(self.opening + sum(r["amount"] for r in self.bank))

    @property
    def ledger_closing(self):
        return money(self.opening + sum(r["amount"] for r in self.ledger))

    def line(self, line_id):
        for r in self.bank + self.ledger:
            if r["id"] == line_id:
                return r
        return None


def build_case(case_id, company_index, issue_types, variant=0):
    rng = random.Random(case_id)
    co = COMPANIES[company_index]
    b = _Builder(rng, co)
    slots = _ordinary(b, rng.randint(15, 20))
    pieces = [_issue(b, kind, variant) for kind in issue_types]
    for side, prefix in ((b.bank, "B"), (b.ledger, "L")):
        side.sort(key=lambda r: (r["date"], r["_seq"]))
        for i, r in enumerate(side, 1):
            r["id"] = f"{prefix}{i:02d}"
            del r["_seq"]
    ids = lambda rows: [r["id"] for r in rows]
    slot_map = {le["id"]: frozenset(ids(bls)) for le, bls in slots}
    required, optional, issues = [], [], []
    for n, p in enumerate(pieces):
        for le, bls in p.slots:
            slot_map[le["id"]] = frozenset(ids(bls))
        required += [{"issue": n, "amount": money(a), "related": frozenset(ids(rows))} for a, rows in p.req]
        optional += [{"issue": n, "amount": money(a), "related": frozenset(ids(rows))} for a, rows in p.opt]
        issues.append({"type": p.type, "bank_ids": ids(p.bank), "ledger_ids": ids(p.ledger), "amount": p.amount})
    return Case(case_id, co["name"], tuple(issue_types), b.bank, b.ledger, slot_map, required, optional, issues)


# 32 cases: 4 clean, every issue type alone twice, 8 pairs and 4 triples.
PLAN = (
    [("clean", ())] * 4
    + [(t, (t,)) for t in ISSUE_TYPES for _ in range(2)]
    + [("pair", combo) for combo in [
        ("timing", "bank_fee"), ("timing", "fx_rounding"), ("bank_fee", "transposition"), ("partial_payment", "fx_rounding"),
        ("timing", "missing_receipt"), ("bank_fee", "duplicate"), ("fx_rounding", "unknown_payee"), ("transposition", "duplicate"),
    ]]
    + [("triple", combo) for combo in [
        ("timing", "bank_fee", "partial_payment"), ("timing", "fx_rounding", "transposition"),
        ("bank_fee", "timing", "unknown_payee"), ("partial_payment", "missing_receipt", "duplicate"),
    ]]
)


def all_cases():
    cases, seen = [], {}
    for n, (_, combo) in enumerate(PLAN):
        variant = seen.get(combo, 0)
        seen[combo] = variant + 1
        cases.append(build_case(f"RC-{n + 1:02d}", n % len(COMPANIES), combo, variant))
    return cases


CASES = all_cases()

#!/usr/bin/env python3
"""fx-book - what a foreign transaction really cost you in rupees.

Record the mid-market rate you saw and the rate you were charged. Every
transaction gets a markup in rupees and in percent, every card gets its
actual average against the terms it advertises, and a merchant conversion
is flagged. No dependencies, no network, no clock reads.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from datetime import date

DEFAULT_DATA = "fx-book.json"
OVER_TERMS_PP = 0.5
CURRENCIES = ("USD", "EUR", "GBP", "AED", "SGD", "THB", "JPY", "AUD", "CAD", "CHF", "HKD", "MYR", "LKR", "NPR")


class UserError(Exception):
    """Something the person running the tool can fix."""


def empty_book():
    return {
        "version": 1,
        "cards": {},
        "transactions": {},
        "counters": {"card": 0, "transaction": 0},
    }


def load(path):
    if not os.path.exists(path):
        return empty_book()
    with open(path, "r", encoding="utf-8") as handle:
        raw = handle.read()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise UserError("error: %s is not valid JSON (%s)" % (path, exc.msg))
    if not isinstance(data, dict) or data.get("version") != 1:
        raise UserError("error: %s is not an fx-book file (version 1 expected)" % path)
    for key in ("cards", "transactions"):
        if not isinstance(data.get(key), dict):
            raise UserError("error: %s has no %r section" % (path, key))
    counters = data.get("counters")
    if not isinstance(counters, dict):
        counters = {}
        data["counters"] = counters
    for key in ("card", "transaction"):
        if not isinstance(counters.get(key), int):
            counters[key] = 0
    return data


def save(path, data):
    directory = os.path.dirname(os.path.abspath(path)) or "."
    handle_fd, tmp = tempfile.mkstemp(prefix=".fx-book-", dir=directory)
    try:
        with os.fdopen(handle_fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
AMOUNT_RE = re.compile(r"^\d+(\.\d{1,2})?$")
RATE_RE = re.compile(r"^\d+(\.\d{1,4})?$")
PCT_RE = re.compile(r"^\d+(\.\d{1,2})?$")


def parse_date(text, what):
    if not DATE_RE.match(text or ""):
        raise UserError("error: %s needs a date as YYYY-MM-DD, got %r" % (what, text))
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise UserError("error: %s is not a real date: %r" % (what, text))


def parse_minor(text, what):
    """A money amount with up to two decimals, returned in minor units."""
    if not AMOUNT_RE.match(text or ""):
        raise UserError("error: %s needs an amount like 120 or 120.50, got %r" % (what, text))
    whole, _, frac = text.partition(".")
    return int(whole) * 100 + int((frac + "00")[:2])


def parse_rate(text, what):
    """Rupees per unit with up to four decimals, returned in paise."""
    if not RATE_RE.match(text or ""):
        raise UserError("error: %s needs a rate like 83.2 or 83.2014, got %r" % (what, text))
    whole, _, frac = text.partition(".")
    frac = (frac + "0000")[:4]
    paise = int(whole) * 100 + int(frac[:2])
    if int(frac[2:]) >= 50:
        paise += 1
    if paise <= 0:
        raise UserError("error: %s must be more than zero, got %r" % (what, text))
    return paise


def parse_pct(text, what):
    if not PCT_RE.match(text or ""):
        raise UserError("error: %s needs a percentage like 3.5, got %r" % (what, text))
    whole, _, frac = text.partition(".")
    hundredths = int(whole) * 100 + int((frac + "00")[:2])
    return hundredths


def money(paise):
    return "Rs %d.%02d" % (paise // 100, paise % 100)


def minor_text(minor, currency):
    return "%s %d.%02d" % (currency, minor // 100, minor % 100)


def pct(hundredths):
    return "%d.%02d%%" % (hundredths // 100, hundredths % 100)


def plural(count, word, many=None):
    return "%d %s" % (count, word if count == 1 else (many or word + "s"))


def numbers(transaction):
    mid = transaction["amount_minor"] * transaction["rate_mid_paise"] // 100
    charged = transaction["amount_minor"] * transaction["rate_charged_paise"] // 100 + transaction["fee_paise"]
    markup = charged - mid
    markup_hundredths = 0 if mid == 0 else (markup * 10000 + mid // 2) // mid
    return {"mid": mid, "charged": charged, "markup": markup, "markup_hundredths": markup_hundredths}


def over_terms(card, numbers_):
    """Is the actual markup more than the card's own terms plus the tolerance?"""
    allowed = numbers_["mid"] + numbers_["mid"] * card["markup_hundredths"] // 10000 + card["fee_flat_paise"]
    tolerance = numbers_["mid"] * OVER_TERMS_PP // 100
    return numbers_["charged"] > allowed + tolerance, allowed


def cmd_card(data, args):
    name = (args.name or "").strip()
    if not name:
        raise UserError("error: a card needs a name")
    markup = parse_pct(args.markup, "--markup")
    fee_flat = parse_minor(args.fee_flat, "--fee-flat") if args.fee_flat is not None else 0
    data["counters"]["card"] += 1
    card_id = "c%d" % data["counters"]["card"]
    data["cards"][card_id] = {
        "name": name,
        "markup_hundredths": markup,
        "fee_flat_paise": fee_flat,
    }
    return ["added %s %s (terms %s + %s per transaction)" % (card_id, name, pct(markup), money(fee_flat))]


def cmd_txn(data, args):
    card = data["cards"].get(args.card)
    if card is None:
        raise UserError("error: no card %r in this book, add it with 'card add'" % args.card)
    label = (args.label or "").strip()
    if not label:
        raise UserError("error: a transaction needs a label")
    currency = (args.currency or "").strip().upper()
    if currency not in CURRENCIES:
        raise UserError("error: --currency must be one of %s" % ", ".join(CURRENCIES))
    amount = parse_minor(args.amount, "--amount")
    if amount <= 0:
        raise UserError("error: --amount must be more than zero, got %r" % args.amount)
    mid = parse_rate(args.mid, "--mid")
    charged = parse_rate(args.charged, "--charged")
    fee = parse_minor(args.fee, "--fee") if args.fee is not None else 0
    on = parse_date(args.on, "--on")
    data["counters"]["transaction"] += 1
    txn_id = "t%d" % data["counters"]["transaction"]
    data["transactions"][txn_id] = {
        "label": label,
        "card": args.card,
        "currency": currency,
        "amount_minor": amount,
        "rate_mid_paise": mid,
        "rate_charged_paise": charged,
        "fee_paise": fee,
        "on": on.isoformat(),
        "dcc": bool(args.dcc),
    }
    result = numbers(data["transactions"][txn_id])
    return [
        "%s %s on %s: %s cost %s, mid-market %s, markup %s (%s)"
        % (
            txn_id,
            label,
            on.isoformat(),
            minor_text(amount, currency),
            money(result["charged"]),
            money(result["mid"]),
            money(result["markup"]),
            pct(result["markup_hundredths"]),
        )
    ]


def cmd_report(data, args):
    start = parse_date(args.start, "--from")
    end = parse_date(args.end, "--to")
    if end < start:
        raise UserError("error: --to %s is before --from %s" % (end.isoformat(), start.isoformat()))
    rows = []
    for txn_id, transaction in data["transactions"].items():
        on = date.fromisoformat(transaction["on"])
        if start <= on <= end:
            rows.append((on, txn_id, transaction))
    if not rows:
        return ["report %s to %s: no transactions in this range" % (start.isoformat(), end.isoformat())]
    rows.sort(key=lambda row: (row[0], row[1]))
    lines = ["report %s to %s" % (start.isoformat(), end.isoformat())]
    cards = {}
    total_mid = total_charged = 0
    dcc_count = over_count = 0
    for on, txn_id, transaction in rows:
        card = data["cards"][transaction["card"]]
        result = numbers(transaction)
        flags = []
        if transaction["dcc"]:
            flags.append("DCC")
            dcc_count += 1
        over, _ = over_terms(card, result)
        if over:
            flags.append("OVER TERMS")
            over_count += 1
        lines.append(
            "  %s %s %s %s on %s: mid %s, charged %s, markup %s (%s)%s"
            % (
                txn_id,
                on.isoformat(),
                transaction["label"],
                minor_text(transaction["amount_minor"], transaction["currency"]),
                card["name"],
                money(result["mid"]),
                money(result["charged"]),
                money(result["markup"]),
                pct(result["markup_hundredths"]),
                ("  " + " ".join(flags)) if flags else "",
            )
        )
        bucket = cards.setdefault(transaction["card"], {"count": 0, "mid": 0, "charged": 0, "over": 0})
        bucket["count"] += 1
        bucket["mid"] += result["mid"]
        bucket["charged"] += result["charged"]
        if over:
            bucket["over"] += 1
        total_mid += result["mid"]
        total_charged += result["charged"]
    lines.append("by card")
    for card_id in sorted(cards, key=lambda key: data["cards"][key]["name"]):
        bucket = cards[card_id]
        card = data["cards"][card_id]
        markup = bucket["charged"] - bucket["mid"]
        average = 0 if bucket["mid"] == 0 else (markup * 10000 + bucket["mid"] // 2) // bucket["mid"]
        lines.append(
            "  %s (terms %s + %s): %s, %s spent, markup %s (%s average), %s"
            % (
                card["name"],
                pct(card["markup_hundredths"]),
                money(card["fee_flat_paise"]),
                plural(bucket["count"], "transaction"),
                money(bucket["charged"]),
                money(markup),
                pct(average),
                plural(bucket["over"], "over terms", "over terms"),
            )
        )
    markup = total_charged - total_mid
    average = 0 if total_mid == 0 else (markup * 10000 + total_mid // 2) // total_mid
    lines.append(
        "%s, %s spent, markup %s (%s), %s, %s"
        % (
            plural(len(rows), "transaction"),
            money(total_charged),
            money(markup),
            pct(average),
            plural(dcc_count, "merchant conversion", "merchant conversions"),
            plural(over_count, "over terms", "over terms"),
        )
    )
    return lines


def build_parser():
    parser = argparse.ArgumentParser(
        prog="fx-book",
        description="What a foreign transaction really cost you in rupees.",
    )
    parser.add_argument("--data", default=DEFAULT_DATA, help="path to the book (default %s)" % DEFAULT_DATA)
    sub = parser.add_subparsers(dest="command")

    card = sub.add_parser("card", help="record a card and the terms it advertises")
    card.add_argument("name")
    card.add_argument("--markup", required=True, help="advertised markup in percent, e.g. 3.5")
    card.add_argument("--fee-flat", help="flat fee per transaction in rupees")
    card.set_defaults(func=cmd_card)

    txn = sub.add_parser("txn", help="record one foreign transaction")
    txn.add_argument("label")
    txn.add_argument("--card", required=True)
    txn.add_argument("--currency", required=True)
    txn.add_argument("--amount", required=True)
    txn.add_argument("--mid", required=True, help="mid-market rate you saw, rupees per unit")
    txn.add_argument("--charged", required=True, help="rate you were actually charged, rupees per unit")
    txn.add_argument("--on", required=True)
    txn.add_argument("--fee", help="any fee on this transaction, in rupees")
    txn.add_argument("--dcc", action="store_true", help="the merchant converted to rupees")
    txn.set_defaults(func=cmd_txn)

    report = sub.add_parser("report", help="markup per transaction and per card")
    report.add_argument("--from", dest="start", required=True)
    report.add_argument("--to", dest="end", required=True)
    report.set_defaults(func=cmd_report)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help(sys.stderr)
        return 2
    try:
        data = load(args.data)
        lines = args.func(data, args)
        if args.command in ("card", "txn"):
            save(args.data, data)
        for line in lines:
            print(line)
    except UserError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except OSError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

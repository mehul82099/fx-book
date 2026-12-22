# fx-book

What a foreign transaction really cost you in rupees: the mid-market rate you saw, the rate you were charged, the markup in rupees and percent, and whether your card went over the terms it advertises.

One JSON file, one Python file, no dependencies, no network, and no clock reads.

## The problem

Razorpay's Fix My Itch list carries this one in **Payment Issues**: "Why is foreign transaction pricing still confusing for consumers?", itch score 63.2. Checked on the live list on **2026-12-22** (`razorpay.com/m/fix-my-itch`, ALL PROBLEMS, Payment Issues filter).

The list is curated by Razorpay from what people submitted. The score is theirs, not a demand survey, and this repo does not claim the problem is big or that anyone asked for this tool. It is the lowest score in that filter, which is what Razorpay's own curation says about it.

The confusing part is that four things move at once: the mid-market rate, the card's markup, any flat fee, and a merchant that converts the bill to rupees before your bank ever sees it. This tool writes all four down per transaction and turns them into one number you can compare.

## What it does

| Command | What it records |
| --- | --- |
| `card NAME --markup PCT [--fee-flat R]` | a card and the terms it advertises |
| `txn LABEL --card C --currency CUR --amount N --mid RATE --charged RATE --on DATE [--fee R] [--dcc]` | one foreign transaction |
| `report --from DATE --to DATE` | markup per transaction, per card, and in total |

`--mid` is the mid-market rate you looked up on the day, in rupees per unit. `--charged` is the rate that actually hit your statement, also in rupees per unit. `--fee` is any separate charge on that transaction, in rupees. `--dcc` marks a merchant conversion: the merchant, not your bank, chose the rate.

Nothing else: no rates fetched, no bank login, no GST computation, no card recommendation.

## Quick start

Run in a folder of its own; the book is `fx-book.json` there.

```
$ python3 fx_book.py card "Visa debit" --markup 3.5 --fee-flat 0
added c1 Visa debit (terms 3.50% + Rs 0.00 per transaction)
$ python3 fx_book.py card "Niyo card" --markup 0.0 --fee-flat 0
added c2 Niyo card (terms 0.00% + Rs 0.00 per transaction)
$ python3 fx_book.py txn "Adobe subscription" --card c1 --currency USD --amount 19.99 --mid 83.20 --charged 86.11 --on 2026-12-03
t1 Adobe subscription on 2026-12-03: USD 19.99 cost Rs 1721.33, mid-market Rs 1663.16, markup Rs 58.17 (3.50%)
$ python3 fx_book.py txn "Hotel deposit" --card c1 --currency THB --amount 4200 --mid 2.41 --charged 2.56 --on 2026-12-06 --dcc
t2 Hotel deposit on 2026-12-06: THB 4200.00 cost Rs 10752.00, mid-market Rs 10122.00, markup Rs 630.00 (6.22%)
$ python3 fx_book.py txn "Airport ATM" --card c1 --currency USD --amount 100 --mid 83.20 --charged 83.20 --on 2026-12-07 --fee 450
t3 Airport ATM on 2026-12-07: USD 100.00 cost Rs 8770.00, mid-market Rs 8320.00, markup Rs 450.00 (5.41%)
$ python3 fx_book.py txn "Book shop" --card c2 --currency GBP --amount 24.50 --mid 105.40 --charged 105.40 --on 2026-12-09
t4 Book shop on 2026-12-09: GBP 24.50 cost Rs 2582.30, mid-market Rs 2582.30, markup Rs 0.00 (0.00%)
$ python3 fx_book.py report --from 2026-12-01 --to 2026-12-31
report 2026-12-01 to 2026-12-31
  t1 2026-12-03 Adobe subscription USD 19.99 on Visa debit: mid Rs 1663.16, charged Rs 1721.33, markup Rs 58.17 (3.50%)
  t2 2026-12-06 Hotel deposit THB 4200.00 on Visa debit: mid Rs 10122.00, charged Rs 10752.00, markup Rs 630.00 (6.22%)  DCC OVER TERMS
  t3 2026-12-07 Airport ATM USD 100.00 on Visa debit: mid Rs 8320.00, charged Rs 8770.00, markup Rs 450.00 (5.41%)  OVER TERMS
  t4 2026-12-09 Book shop GBP 24.50 on Niyo card: mid Rs 2582.30, charged Rs 2582.30, markup Rs 0.00 (0.00%)
by card
  Niyo card (terms 0.00% + Rs 0.00): 1 transaction, Rs 2582.30 spent, markup Rs 0.00 (0.00% average), 0 over terms
  Visa debit (terms 3.50% + Rs 0.00): 3 transactions, Rs 21243.33 spent, markup Rs 1138.17 (5.66% average), 2 over terms
4 transactions, Rs 23825.63 spent, markup Rs 1138.17 (5.02%), 1 merchant conversion, 2 over terms
```

## What the numbers mean

- **Mid-market cost**: `amount x mid rate`. What the same purchase would have cost at the rate you looked up.
- **Charged**: `amount x charged rate + fee`. What it actually cost.
- **Markup**: charged minus mid, in rupees, and as a percent of the mid-market cost.
- **OVER TERMS**: the charged total is above what the card's own advertised terms would produce, plus half a percentage point of slack. It answers "did this card charge more than it says it charges".
- **DCC**: the merchant converted to rupees. The flag is yours to set; the tool does not detect it.
- **By card**: transactions, rupees spent, markup in rupees, the average markup percent, and how many went over terms. This is the comparison that matters when you carry two cards.

Every report takes `--from` and `--to`, so the same book gives the same numbers later. The tool never reads the clock; a missing date is an error, not today.

## Limits

- It records what you type. The mid-market rate is whatever you looked up and wrote down; a different source on a different hour gives a different markup.
- **GST is not modelled.** Indian cards charge 18% GST on the markup, and the calculators in the landscape section below include it. This tool does not, so the rupees you actually paid are a little higher than the markup shown.
- Rewards, lounge spend thresholds, monthly fee waivers and per-statement caps are not modelled. Only the markup percent and one flat fee per card.
- A transaction in the same currency as your card is not handled; this is for foreign-currency spends only.
- `--charged` must be the rate on your statement, not the amount divided by the mid rate by hand.
- One JSON file, one person at a time. No locking, no encryption, no history, no undo beyond your own copy.
- Durability is limited to what is tested here: a write goes to a temporary file in the same folder and is then swapped in, so a failed write leaves the old book intact. There is no backup.
- Dates are `YYYY-MM-DD` only, with no timezone handling. Rupees only, with the foreign amount in that currency's minor units.
- Python 3.9 or newer. No third-party packages.

## Landscape, checked 2026-12-22

None of these were used, tested or compared in detail; they are what a search for this problem turns up, so that nobody mistakes this repo for the only option.

- **Forex markup and DCC calculators for Indian cards**: Accurate Paisa, 9cards, CardLens, ChoiceIQ, BenchmarkSutra, Oriz Cards. They compute what one purchase costs with a given card, and most include the GST on the markup.
- **Card comparison sites** that rank cards by markup and rewards.

Those answer "what would this cost on card X". This repo answers "what did my cards actually charge me, transaction by transaction, and did any of it go over the terms". It is a record, not a calculator, and it is much smaller than any of them on purpose.

## Tests

```
python -m unittest -v
```

22 tests, standard library only. They cover card and transaction records, currency and amount validation, rate parsing and rounding, fee handling, markup arithmetic, the over-terms check at and above the tolerance, the DCC flag, per-card averages and totals, range filtering and reversed ranges, and a failed atomic replace leaving the old book intact with no temporary file behind.

CI runs the same suite on ubuntu-24.04 and windows-latest with Python 3.9 and 3.13.

## License

MIT. Copyright (c) 2026 Mehul Jhabak.

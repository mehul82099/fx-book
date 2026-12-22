import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

import fx_book as fx


class BookCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "book.json")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = fx.main(["--data", self.path] + list(args))
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 2
        return code, out.getvalue(), err.getvalue()

    def seed(self):
        self.run_cli("card", "Visa debit", "--markup", "3.5")
        self.run_cli("card", "Niyo card", "--markup", "0")
        self.run_cli("txn", "Adobe", "--card", "c1", "--currency", "USD", "--amount", "19.99",
                     "--mid", "83.20", "--charged", "86.11", "--on", "2026-12-03")
        self.run_cli("txn", "Hotel", "--card", "c1", "--currency", "THB", "--amount", "4200",
                     "--mid", "2.41", "--charged", "2.56", "--on", "2026-12-06", "--dcc")


class TestCard(BookCase):
    def test_card_line(self):
        code, out, err = self.run_cli("card", "Visa debit", "--markup", "3.5", "--fee-flat", "25")
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(out, "added c1 Visa debit (terms 3.50% + Rs 25.00 per transaction)\n")

    def test_card_bad_markup(self):
        code, _, err = self.run_cli("card", "Visa", "--markup", "three")
        self.assertEqual(code, 2)
        self.assertIn("needs a percentage", err)

    def test_card_needs_a_name(self):
        code, _, err = self.run_cli("card", "   ", "--markup", "3")
        self.assertEqual(code, 2)
        self.assertIn("a card needs a name", err)


class TestTxn(BookCase):
    def setUp(self):
        super().setUp()
        self.run_cli("card", "Visa debit", "--markup", "3.5")

    def test_txn_line(self):
        code, out, _ = self.run_cli("txn", "Adobe", "--card", "c1", "--currency", "usd", "--amount", "19.99",
                                    "--mid", "83.20", "--charged", "86.11", "--on", "2026-12-03")
        self.assertEqual(code, 0)
        self.assertEqual(out, "t1 Adobe on 2026-12-03: USD 19.99 cost Rs 1721.33, mid-market Rs 1663.16, markup Rs 58.17 (3.50%)\n")

    def test_unknown_card(self):
        code, _, err = self.run_cli("txn", "Adobe", "--card", "c9", "--currency", "USD", "--amount", "10",
                                    "--mid", "83", "--charged", "86", "--on", "2026-12-03")
        self.assertEqual(code, 2)
        self.assertIn("no card 'c9'", err)

    def test_unknown_currency(self):
        code, _, err = self.run_cli("txn", "Adobe", "--card", "c1", "--currency", "XYZ", "--amount", "10",
                                    "--mid", "83", "--charged", "86", "--on", "2026-12-03")
        self.assertEqual(code, 2)
        self.assertIn("--currency must be one of", err)

    def test_zero_amount(self):
        code, _, err = self.run_cli("txn", "Adobe", "--card", "c1", "--currency", "USD", "--amount", "0",
                                    "--mid", "83", "--charged", "86", "--on", "2026-12-03")
        self.assertEqual(code, 2)
        self.assertIn("must be more than zero", err)

    def test_bad_rate(self):
        code, _, err = self.run_cli("txn", "Adobe", "--card", "c1", "--currency", "USD", "--amount", "10",
                                    "--mid", "83.12345", "--charged", "86", "--on", "2026-12-03")
        self.assertEqual(code, 2)
        self.assertIn("needs a rate", err)

    def test_fee_adds_to_markup(self):
        _, out, _ = self.run_cli("txn", "ATM", "--card", "c1", "--currency", "USD", "--amount", "100",
                                 "--mid", "83.20", "--charged", "83.20", "--on", "2026-12-07", "--fee", "450")
        self.assertIn("markup Rs 450.00 (5.41%)", out)


class TestReport(BookCase):
    def setUp(self):
        super().setUp()
        self.seed()

    def test_rows(self):
        code, out, _ = self.run_cli("report", "--from", "2026-12-01", "--to", "2026-12-31")
        self.assertEqual(code, 0)
        self.assertIn("t1 2026-12-03 Adobe USD 19.99 on Visa debit: mid Rs 1663.16, charged Rs 1721.33, markup Rs 58.17 (3.50%)", out)
        self.assertIn("t2 2026-12-06 Hotel THB 4200.00 on Visa debit: mid Rs 10122.00, charged Rs 10752.00, markup Rs 630.00 (6.22%)  DCC OVER TERMS", out)

    def test_exact_terms_is_not_over(self):
        _, out, _ = self.run_cli("report", "--from", "2026-12-01", "--to", "2026-12-31")
        line = [l for l in out.splitlines() if l.strip().startswith("t1 ")][0]
        self.assertNotIn("OVER TERMS", line)

    def test_by_card_and_totals(self):
        _, out, _ = self.run_cli("report", "--from", "2026-12-01", "--to", "2026-12-31")
        self.assertIn("Visa debit (terms 3.50% + Rs 0.00): 2 transactions, Rs 12473.33 spent, markup Rs 688.17 (5.84% average), 1 over terms", out)
        self.assertIn("2 transactions, Rs 12473.33 spent, markup Rs 688.17 (5.84%), 1 merchant conversion, 1 over terms", out)

    def test_zero_markup_card_is_clean(self):
        self.run_cli("txn", "Book", "--card", "c2", "--currency", "GBP", "--amount", "24.50",
                     "--mid", "105.40", "--charged", "105.40", "--on", "2026-12-09")
        _, out, _ = self.run_cli("report", "--from", "2026-12-09", "--to", "2026-12-09")
        self.assertNotIn("OVER TERMS", out)

    def test_range_filters(self):
        _, out, _ = self.run_cli("report", "--from", "2026-12-05", "--to", "2026-12-07")
        self.assertIn("t2 2026-12-06", out)
        self.assertNotIn("t1 2026-12-03", out)

    def test_empty_range(self):
        _, out, _ = self.run_cli("report", "--from", "2026-01-01", "--to", "2026-01-31")
        self.assertEqual(out, "report 2026-01-01 to 2026-01-31: no transactions in this range\n")

    def test_reversed_range(self):
        code, _, err = self.run_cli("report", "--from", "2026-12-31", "--to", "2026-12-01")
        self.assertEqual(code, 2)
        self.assertIn("is before --from", err)


class TestHelpers(BookCase):
    def test_rate_rounding(self):
        self.assertEqual(fx.parse_rate("83.20", "--mid"), 8320)
        self.assertEqual(fx.parse_rate("83.2014", "--mid"), 8320)
        self.assertEqual(fx.parse_rate("83.2050", "--mid"), 8321)

    def test_minor_units(self):
        self.assertEqual(fx.parse_minor("120", "--amount"), 12000)
        self.assertEqual(fx.parse_minor("120.5", "--amount"), 12050)

    def test_percent_parse(self):
        self.assertEqual(fx.parse_pct("3.5", "--markup"), 350)
        self.assertEqual(fx.pct(350), "3.50%")


class TestStorage(BookCase):
    def test_corrupt_file(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write("{nope")
        code, _, err = self.run_cli("report", "--from", "2026-12-01", "--to", "2026-12-31")
        self.assertEqual(code, 2)
        self.assertIn("not valid JSON", err)

    def test_wrong_version(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump({"version": 9}, handle)
        code, _, err = self.run_cli("report", "--from", "2026-12-01", "--to", "2026-12-31")
        self.assertEqual(code, 2)
        self.assertIn("version 1 expected", err)

    def test_failed_replace_keeps_the_old_file(self):
        self.seed()
        with open(self.path, encoding="utf-8") as handle:
            before = handle.read()
        real_replace = os.replace

        def boom(src, dst):
            raise OSError("disk full")

        os.replace = boom
        try:
            code, _, err = self.run_cli("card", "Another", "--markup", "2")
        finally:
            os.replace = real_replace
        self.assertEqual(code, 2)
        self.assertIn("disk full", err)
        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), before)
        self.assertEqual([n for n in os.listdir(self.dir) if n.startswith(".fx-book-")], [])


if __name__ == "__main__":
    unittest.main()

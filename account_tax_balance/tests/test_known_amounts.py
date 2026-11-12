# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The tax balance agrees with the tax of the invoices posted in the period.

The expected numbers come from the invoices below, added up by hand, not from the code under test. The tax is 10 %:

    2024-12-31  base 300, tax 30   before the period
    2025-03-10  base 100, tax 10   in the period
    2025-06-15  base 250, tax 25   in the period
    2026-02-01  base 400, tax 40   after the period

The period is the calendar year 2025: the base balance is 350 and the tax balance is 35. The invoices outside the
period are in no balance of it, and the period of 2026 holds only the last one.
"""
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

INVOICES = (
    ("2024-12-31", 300.0),
    ("2025-03-10", 100.0),
    ("2025-06-15", 250.0),
    ("2026-02-01", 400.0),
)


@tagged("post_install", "-at_install")
class TestKnownAmounts(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tax = cls.env["account.tax"].create(
            {
                "name": "Known amounts 10 %",
                "amount": 10.0,
                "amount_type": "percent",
                "type_tax_use": "sale",
            }
        )
        for date, base in INVOICES:
            cls.init_invoice(
                "out_invoice",
                invoice_date=date,
                post=True,
                amounts=[base],
                taxes=cls.tax,
            )

    def _balances(self, date_from, date_to):
        tax = self.tax.with_context(
            from_date=date_from, to_date=date_to, target_move="posted"
        )
        return tax.base_balance, tax.balance

    def test_tax_balance_adds_up_the_invoices_of_the_period(self):
        base, tax = self._balances("2025-01-01", "2025-12-31")
        self.assertEqual(base, 350.0)
        self.assertEqual(tax, 35.0)

    def test_tax_balance_equals_the_tax_lines_of_the_period(self):
        """The balance is the tax the invoices carry: the credit of their tax lines, here 10 + 25."""
        lines = self.env["account.move.line"].search(
            [
                ("tax_line_id", "=", self.tax.id),
                ("parent_state", "=", "posted"),
                ("date", ">=", "2025-01-01"),
                ("date", "<=", "2025-12-31"),
            ]
        )
        self.assertEqual(sorted(lines.mapped("credit")), [10.0, 25.0])
        self.assertEqual(sum(lines.mapped("credit")), self._balances("2025-01-01", "2025-12-31")[1])

    def test_pair_an_invoice_outside_the_period_is_not_in_its_balance(self):
        base, tax = self._balances("2025-01-01", "2025-12-31")
        self.assertNotEqual(base, 650.0, "the invoice before the period is counted")
        self.assertNotEqual(tax, 65.0, "the invoice after the period is counted")
        self.assertEqual(self._balances("2026-01-01", "2026-12-31"), (400.0, 40.0))
        self.assertEqual(self._balances("2024-01-01", "2024-12-31"), (300.0, 30.0))

# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The trial balance and the general ledger agree with postings whose sums are known.

The expected numbers come from the postings below, added up by hand, not from the code under test:

    2024-12-31  receivable Dr 400 / revenue Cr 400   before the period
    2025-03-10  receivable Dr 1000 / revenue Cr 1000  in the period
    2025-06-15  receivable Dr 250 / revenue Cr 250    in the period
    2026-02-01  receivable Dr 700 / revenue Cr 700    after the period

The period is the calendar year 2025 and is also the fiscal year. The receivable account is a balance
sheet account: the posting before the period is its initial balance of 400. The revenue account is a
profit and loss account: what it earned before the fiscal year is not its initial balance (it goes to
the unaffected earnings). The posting after the period appears nowhere.
"""
import io

import openpyxl

from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

DATE_FROM = "2025-01-01"
DATE_TO = "2025-12-31"
POSTINGS = (
    ("2024-12-31", 400.0),
    ("2025-03-10", 1000.0),
    ("2025-06-15", 250.0),
    ("2026-02-01", 700.0),
)


@tagged("post_install", "-at_install")
class TestKnownAmounts(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.receivable = cls.company_data["default_account_receivable"]
        cls.revenue = cls.company_data["default_account_revenue"]
        journal = cls.company_data["default_journal_misc"]
        for date, amount in POSTINGS:
            move = cls.env["account.move"].create(
                {
                    "journal_id": journal.id,
                    "date": date,
                    "line_ids": [
                        (
                            0,
                            0,
                            {
                                "account_id": cls.receivable.id,
                                "partner_id": cls.partner_a.id,
                                "debit": amount,
                                "credit": 0.0,
                            },
                        ),
                        (
                            0,
                            0,
                            {
                                "account_id": cls.revenue.id,
                                "debit": 0.0,
                                "credit": amount,
                            },
                        ),
                    ],
                }
            )
            move.action_post()

    def _trial_balance(self, date_from=DATE_FROM, date_to=DATE_TO):
        wizard = self.env["trial.balance.report.wizard"].create(
            {
                "date_from": date_from,
                "date_to": date_to,
                "fy_start_date": DATE_FROM,
                "target_move": "posted",
                "hide_account_at_0": False,
                "company_id": self.env.company.id,
                "show_partner_details": False,
            }
        )
        data = wizard._prepare_report_data()
        values = self.env[
            "report.account_financial_report.trial_balance"
        ]._get_report_values(wizard, data)
        return {
            line["id"]: line
            for line in values["trial_balance"]
            if line["type"] == "account_type"
        }

    def _general_ledger(self, date_from=DATE_FROM, date_to=DATE_TO):
        wizard = self.env["general.ledger.report.wizard"].create(
            {
                "date_from": date_from,
                "date_to": date_to,
                "fy_start_date": DATE_FROM,
                "target_move": "posted",
                "hide_account_at_0": False,
                "company_id": self.env.company.id,
                "centralize": False,
            }
        )
        data = wizard._prepare_report_data()
        values = self.env[
            "report.account_financial_report.general_ledger"
        ]._get_report_values(wizard, data)
        return {line["id"]: line for line in values["general_ledger"]}

    def test_trial_balance_adds_up_the_postings_of_the_period(self):
        rows = self._trial_balance()
        receivable = rows[self.receivable.id]
        self.assertEqual(receivable["initial_balance"], 400.0)
        self.assertEqual(receivable["debit"], 1250.0)
        self.assertEqual(receivable["credit"], 0.0)
        self.assertEqual(receivable["ending_balance"], 1650.0)
        revenue = rows[self.revenue.id]
        self.assertEqual(revenue["initial_balance"], 0.0)
        self.assertEqual(revenue["debit"], 0.0)
        self.assertEqual(revenue["credit"], 1250.0)
        self.assertEqual(revenue["ending_balance"], -1250.0)
        # a trial balance balances: the debits equal the credits, the initial and the ending sums are zero
        self.assertEqual(sum(row["debit"] for row in rows.values()), 1250.0)
        self.assertEqual(sum(row["credit"] for row in rows.values()), 1250.0)
        self.assertEqual(sum(row["initial_balance"] for row in rows.values()), 0.0)
        self.assertEqual(sum(row["ending_balance"] for row in rows.values()), 0.0)

    def test_pair_a_posting_outside_the_period_is_not_in_the_period(self):
        """The posting before the period is in the initial balance only, the one after the period is nowhere."""
        receivable = self._trial_balance()[self.receivable.id]
        self.assertNotEqual(receivable["debit"], 1650.0, "the posting before the period is counted as the period's")
        self.assertNotEqual(receivable["ending_balance"], 2350.0, "the posting after the period is counted")
        # moving the period to the one that holds only the posting of 2026 leaves the others out of it
        later = self._trial_balance("2026-01-01", "2026-12-31")[self.receivable.id]
        self.assertEqual(later["debit"], 700.0)

    def test_general_ledger_lists_the_postings_of_the_period(self):
        accounts = self._general_ledger()
        receivable = accounts[self.receivable.id]
        self.assertEqual(receivable["init_bal"]["balance"], 400.0)
        self.assertEqual(receivable["fin_bal"]["balance"], 1650.0)
        lines = receivable.get("move_lines") or [
            line
            for group in receivable.get("list_grouped", [])
            for line in group["move_lines"]
        ]
        self.assertEqual(sorted(line["debit"] for line in lines), [250.0, 1000.0])

    def test_pair_the_general_ledger_leaves_the_postings_outside_the_period_out(self):
        accounts = self._general_ledger()
        receivable = accounts[self.receivable.id]
        lines = receivable.get("move_lines") or [
            line
            for group in receivable.get("list_grouped", [])
            for line in group["move_lines"]
        ]
        debits = [line["debit"] for line in lines]
        self.assertNotIn(400.0, debits, "the posting before the period is listed as the period's")
        self.assertNotIn(700.0, debits, "the posting after the period is listed")

    def test_trial_balance_xlsx_carries_the_numbers_of_the_period(self):
        """The XLSX export of the same wizard holds the numbers added up by hand: it is rendered by `report_xlsx`."""
        wizard = self.env["trial.balance.report.wizard"].create(
            {
                "date_from": DATE_FROM,
                "date_to": DATE_TO,
                "fy_start_date": DATE_FROM,
                "target_move": "posted",
                "hide_account_at_0": False,
                "company_id": self.env.company.id,
                "show_partner_details": False,
            }
        )
        report = self.env["ir.actions.report"].search(
            [
                ("report_name", "=", "a_f_r.report_trial_balance_xlsx"),
                ("report_type", "=", "xlsx"),
            ],
            limit=1,
        )
        self.assertTrue(report, "the XLSX report of the trial balance is not declared")
        content, _file_type = report._render_xlsx(
            report.report_name, wizard.ids, wizard._prepare_report_data()
        )
        sheet = openpyxl.load_workbook(io.BytesIO(content)).active
        rows = {
            str(row[0]): row[2:7]
            for row in sheet.iter_rows(values_only=True)
            if row and row[0] is not None
        }
        # initial balance, debit, credit, period balance, ending balance
        self.assertEqual(rows[self.receivable.code], (400.0, 1250.0, 0.0, 1250.0, 1650.0))
        self.assertEqual(rows[self.revenue.code], (0.0, 0.0, 1250.0, -1250.0, -1250.0))
        self.assertNotIn(
            2350.0, rows[self.receivable.code], "the posting after the period is counted"
        )

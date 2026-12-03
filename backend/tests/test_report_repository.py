import unittest

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.repositories.report_repository import ReportRepository


class ReportRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:")
        with self.engine.begin() as connection:
            connection.exec_driver_sql(
                """
                CREATE TABLE report (
                    report_id INTEGER PRIMARY KEY,
                    listing_id INTEGER,
                    target_user_id INTEGER,
                    lead_id INTEGER,
                    tenant_id INTEGER NOT NULL,
                    admin_id INTEGER,
                    reason TEXT NOT NULL,
                    status TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    details TEXT,
                    closure_reason TEXT,
                    created_at DATETIME NOT NULL,
                    assigned_at DATETIME,
                    escalated_at DATETIME,
                    closed_at DATETIME
                )
                """,
            )
            connection.execute(
                text(
                    """
                    INSERT INTO report (
                        report_id, listing_id, tenant_id, reason, status,
                        priority, details, created_at
                    ) VALUES
                        (1, 21, 100, 'scam', 'under_review', 'urgent',
                         'Suspicious payment request', '2026-12-01'),
                        (2, 22, 101, 'scam', 'open', 'normal',
                         'Suspicious listing', '2026-12-02'),
                        (3, 23, 102, 'other', 'open', 'urgent',
                         'Suspicious account', '2026-12-03')
                    """,
                ),
            )
        self.db = Session(self.engine)
        self.repository = ReportRepository(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def test_admin_filters_combine_status_category_priority_and_search(self) -> None:
        results = self.repository.list_for_admin(
            status_filter="under_review",
            reason_filter="scam",
            priority_filter="urgent",
            query="payment",
        )

        self.assertEqual([report.report_id for report in results], [1])

    def test_admin_search_matches_record_identifiers(self) -> None:
        results = self.repository.list_for_admin(query="23")

        self.assertEqual([report.report_id for report in results], [3])


if __name__ == "__main__":
    unittest.main()

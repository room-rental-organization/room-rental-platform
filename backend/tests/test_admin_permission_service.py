import unittest

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_current_user, require_admin_permission
from app.db.base import Base
from app.db.session import get_db
from app.models.admin_permission import AdminPermissionGrant
from app.models.role import Role
from app.models.user import User
from app.models.user_role import UserRole
from app.services.admin_permission_service import (
    AdminPermissionService,
    AdminPermissionStateError,
)


class AdminPermissionServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine, expire_on_commit=False)()
        self.admin = User(
            user_id=1,
            full_name="Admin One",
            phone_no="+27820000001",
            email="admin-one@example.test",
        )
        self.target_admin = User(
            user_id=2,
            full_name="Admin Two",
            phone_no="+27820000002",
            email="admin-two@example.test",
        )
        self.db.add_all(
            [
                self.admin,
                self.target_admin,
                Role(role_id=3, name="admin"),
            ],
        )
        self.db.flush()
        self.db.add_all(
            [
                UserRole(user_id=1, role_id=3),
                UserRole(user_id=2, role_id=3),
                AdminPermissionGrant(
                    user_id=1,
                    permission="permissions.manage",
                ),
            ],
        )
        self.db.commit()
        self.service = AdminPermissionService(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def test_permission_changes_are_audited_and_self_changes_are_denied(
        self,
    ) -> None:
        granted = self.service.grant(
            2,
            1,
            "reports.read",
            "Assign report review responsibilities.",
        )
        self.assertIn("reports.read", granted.permissions)

        history = self.service.history_for_user(2)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0].action, "granted")
        self.assertEqual(history[0].actor_user_id, 1)
        self.assertEqual(
            history[0].reason,
            "Assign report review responsibilities.",
        )

        revoked = self.service.revoke(
            2,
            1,
            "reports.read",
            "Review assignment ended.",
        )
        self.assertNotIn("reports.read", revoked.permissions)
        self.assertEqual(
            [entry.action for entry in self.service.history_for_user(2)],
            ["granted", "revoked"],
        )
        with self.assertRaises(AdminPermissionStateError):
            self.service.grant(
                1,
                1,
                "reports.read",
                "Self-grant is not allowed.",
            )

    def test_permission_guard_requires_admin_role_and_specific_grant(self) -> None:
        app = FastAPI()
        permission_dependency = require_admin_permission("accounts.read")

        @app.get("/admin-data")
        def admin_data(
            current_admin: User = Depends(permission_dependency),
        ) -> dict[str, int]:
            return {"user_id": current_admin.user_id}

        app.dependency_overrides[get_current_user] = lambda: self.admin
        app.dependency_overrides[get_db] = lambda: self.db
        client = TestClient(app)
        try:
            self.assertEqual(client.get("/admin-data").status_code, 403)
            self.db.add(
                AdminPermissionGrant(
                    user_id=1,
                    permission="accounts.read",
                ),
            )
            self.db.commit()
            response = client.get("/admin-data")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"user_id": 1})
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()

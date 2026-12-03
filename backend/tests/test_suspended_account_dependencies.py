import unittest
from unittest.mock import Mock, patch

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.api.dependencies import get_current_user
from app.models.user import User


class SuspendedAccountDependencyTests(unittest.TestCase):
    def test_suspended_account_cannot_authenticate_to_api(self) -> None:
        user = User(
            user_id=7,
            full_name="Tenant",
            phone_no="+27820000007",
            email="tenant@example.test",
        )
        user.is_suspended = True

        with (
            patch("app.api.dependencies.decode_access_claims", return_value=(7, 0)),
            patch("app.api.dependencies.UserRepository") as user_repository,
        ):
            user_repository.return_value.get_by_id.return_value = user

            with self.assertRaises(HTTPException) as raised:
                get_current_user(
                    HTTPAuthorizationCredentials(
                        scheme="Bearer",
                        credentials="access-token",
                    ),
                    Mock(),
                )

        self.assertEqual(raised.exception.status_code, 403)
        self.assertEqual(
            raised.exception.detail,
            "This account is currently restricted.",
        )


if __name__ == "__main__":
    unittest.main()

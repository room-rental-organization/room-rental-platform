import base64
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from pydantic import SecretStr

from app.core.verification_evidence import decrypt_evidence, encrypt_evidence


class VerificationEvidenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.key = base64.urlsafe_b64encode(bytes(range(32))).decode("ascii")
        self.settings = SimpleNamespace(
            verification_evidence_encryption_key=SecretStr(self.key),
        )
        self.settings_patch = patch(
            "app.core.verification_evidence.get_settings",
            return_value=self.settings,
        )
        self.settings_patch.start()
        self.addCleanup(self.settings_patch.stop)

    def test_evidence_is_authenticated_and_bound_to_its_request(self) -> None:
        content = b"private verification document"

        encrypted = encrypt_evidence(12, content)

        self.assertNotIn(content, encrypted)
        self.assertEqual(decrypt_evidence(12, encrypted), content)
        with self.assertRaises(RuntimeError):
            decrypt_evidence(13, encrypted)


if __name__ == "__main__":
    unittest.main()

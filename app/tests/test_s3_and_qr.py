from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, override_settings

from core.qr_service import build_qr_png_bytes, generate_and_store_qr

FUNCTIONS_DIR = Path(__file__).resolve().parent.parent.parent / "functions" / "qr_generator"


class QrAndCloudFunctionTests(SimpleTestCase):
    def test_build_qr_png_bytes_produces_valid_png(self) -> None:
        data = build_qr_png_bytes("TMT-ABCD-1234", "Test Event")
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(len(data), 400)

    @override_settings(
        APP_STORAGE_BACKEND="ydb",
        QR_FUNCTION_URL="https://functions.yandexcloud.net/test-fn",
        QR_FUNCTION_TOKEN="test-token",
    )
    @patch("core.qr_service.requests.post")
    def test_generate_and_store_qr_calls_cloud_function(self, mock_post: MagicMock) -> None:
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"ok": True, "qr_object_key": "qr/e1/TMT-1111-2222.png"}
        mock_post.return_value = mock_resp

        key = generate_and_store_qr("TMT-1111-2222", "Meetup", "qr/e1/TMT-1111-2222.png")
        self.assertEqual(key, "qr/e1/TMT-1111-2222.png")
        mock_post.assert_called_once()
        _, kwargs = mock_post.call_args
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-token")

    @patch.dict(
        "os.environ",
        {
            "S3_PRIVATE_BUCKET": "takemyticket-private-test",
            "S3_ACCESS_KEY_ID": "key",
            "S3_SECRET_ACCESS_KEY": "secret",
        },
    )
    @patch("boto3.client")
    def test_cloud_function_handler_uploads_png(self, mock_boto_client: MagicMock) -> None:
        sys.path.insert(0, str(FUNCTIONS_DIR))
        try:
            import main as fn_main  # type: ignore

            mock_s3 = MagicMock()
            mock_boto_client.return_value = mock_s3

            event = {
                "body": json.dumps(
                    {
                        "ticket_code": "TMT-9999-AAAA",
                        "qr_object_key": "qr/ev1/TMT-9999-AAAA.png",
                    }
                )
            }
            resp = fn_main.handler(event, None)
            self.assertEqual(resp["statusCode"], 200)
            mock_s3.put_object.assert_called_once()
            call_kwargs = mock_s3.put_object.call_args.kwargs
            self.assertEqual(call_kwargs["Bucket"], "takemyticket-private-test")
            self.assertEqual(call_kwargs["Key"], "qr/ev1/TMT-9999-AAAA.png")
            self.assertEqual(call_kwargs["ContentType"], "image/png")
            self.assertTrue(call_kwargs["Body"].startswith(b"\x89PNG\r\n\x1a\n"))
        finally:
            if str(FUNCTIONS_DIR) in sys.path:
                sys.path.remove(str(FUNCTIONS_DIR))

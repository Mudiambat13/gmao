import json

from django.test import SimpleTestCase


class PwaTests(SimpleTestCase):
    def test_manifest_is_served_with_installable_settings(self):
        response = self.client.get("/static/maintenance/manifest.webmanifest")

        self.assertEqual(response.status_code, 200)
        manifest = json.loads(b"".join(response.streaming_content))
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["scope"], "/")
        self.assertEqual(manifest["start_url"], "/")
        self.assertTrue(any(icon["sizes"] == "192x192" for icon in manifest["icons"]))
        self.assertTrue(any(icon["sizes"] == "512x512" for icon in manifest["icons"]))

    def test_service_worker_is_available_at_application_root(self):
        response = self.client.get("/service-worker.js")

        self.assertEqual(response.status_code, 200)
        self.assertIn("javascript", response["Content-Type"])
        content = b"".join(response.streaming_content).decode()
        self.assertIn("request.mode === \"navigate\"", content)

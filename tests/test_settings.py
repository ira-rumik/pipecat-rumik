import unittest

from pipecat.services.settings import NOT_GIVEN

from pipecat_rumik import RumikTTSSettings


class RumikTTSSettingsTests(unittest.TestCase):
    def test_settings_are_sparse_by_default(self):
        settings = RumikTTSSettings()

        self.assertIs(settings.model, NOT_GIVEN)
        self.assertIs(settings.voice, NOT_GIVEN)
        self.assertIs(settings.language, NOT_GIVEN)
        self.assertIs(settings.speaker_id, NOT_GIVEN)
        self.assertIs(settings.description, NOT_GIVEN)
        self.assertIs(settings.temperature, NOT_GIVEN)
        self.assertIs(settings.topk, NOT_GIVEN)
        self.assertIs(settings.max_new_tokens, NOT_GIVEN)

    def test_sparse_delta_does_not_reset_existing_store_fields(self):
        settings = RumikTTSSettings(
            model="custom",
            voice=None,
            language=None,
            speaker_id=0,
            description="warm",
            temperature=0.7,
            topk=40,
            max_new_tokens=2048,
        )

        changed = settings.apply_update(RumikTTSSettings(speaker_id=2))

        self.assertEqual(changed, {"speaker_id": 0})
        self.assertEqual(settings.model, "custom")
        self.assertEqual(settings.description, "warm")
        self.assertEqual(settings.temperature, 0.7)
        self.assertEqual(settings.speaker_id, 2)

    def test_settings_instances_do_not_share_extra_dict(self):
        first = RumikTTSSettings()
        second = RumikTTSSettings()

        first.extra["debug"] = True

        self.assertEqual(second.extra, {})


if __name__ == "__main__":
    unittest.main()

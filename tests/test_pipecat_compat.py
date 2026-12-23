import typing
import unittest

from pipecat.services.settings import NOT_GIVEN

from pipecat_rumik import RumikTTSSettings


class PipecatCompatTests(unittest.TestCase):
    def test_settings_annotations_resolve_against_installed_pipecat(self):
        hints = typing.get_type_hints(RumikTTSSettings)

        self.assertIn(type(NOT_GIVEN), typing.get_args(hints["description"]))
        self.assertIn(type(NOT_GIVEN), typing.get_args(hints["max_new_tokens"]))


if __name__ == "__main__":
    unittest.main()

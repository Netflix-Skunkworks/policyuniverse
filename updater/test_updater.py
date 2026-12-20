import unittest

from updater import MIN_SERVICES, build_service_data, sanity_check, updates_available


def _reference(prefix, display_name, actions):
    return {
        "Name": prefix,
        "ServiceName": display_name,
        "Resources": [],
        "Actions": [
            {
                "Name": name,
                "ActionConditionKeys": [],
                "Annotations": {"Properties": {"IsWrite": True}},
            }
            for name in actions
        ],
    }


def _deployed(prefix, display_name, actions):
    return {
        display_name: {
            "prefix": prefix,
            "description": display_name,
            "arn_format": "",
            "arn_regex": "",
            "docs": {},
            "actions": {
                name: {
                    "description": "",
                    "aws_action_groups": ["ReadWrite"],
                    "calculated_action_group": "Write",
                    "condition_keys": [],
                    "docs": {"api_doc": "", "doc_page": "", "doc_page_rel": ""},
                }
                for name in actions
            },
        }
    }


class BuildServiceDataTest(unittest.TestCase):
    def test_keys_by_display_name(self):
        reference = {"sqs": _reference("sqs", "SQS", ["PurgeQueue"])}
        built = build_service_data(reference, dict(), dict())

        assert list(built) == ["SQS"]
        assert built["SQS"]["prefix"] == "sqs"
        assert list(built["SQS"]["actions"]) == ["PurgeQueue"]

    def test_shared_display_names_are_disambiguated(self):
        reference = {
            "sqs": _reference("sqs", "Queues", ["PurgeQueue"]),
            "mq": _reference("mq", "Queues", ["CreateBroker"]),
        }
        built = build_service_data(reference, dict(), dict())

        assert set(built) == {"Queues (sqs)", "Queues (mq)"}

    def test_legacy_is_matched_on_prefix_not_display_name(self):
        """A renamed service keeps the fields we carry forward."""
        reference = {"wisdom": _reference("wisdom", "Q in Connect", ["GetContent"])}
        deployed = _deployed("wisdom", "Wisdom", ["GetContent"])
        deployed["Wisdom"]["arn_format"] = "arn:aws:wisdom:${Region}:${Account}:x"

        built = build_service_data(reference, dict(), deployed)

        assert list(built) == ["Q in Connect"]
        assert (
            built["Q in Connect"]["arn_format"]
            == "arn:aws:wisdom:${Region}:${Account}:x"
        )


class SanityCheckTest(unittest.TestCase):
    def test_rejects_a_suspiciously_small_build(self):
        service_data = dict(_deployed("sqs", "SQS", ["PurgeQueue"]))
        with self.assertRaises(RuntimeError):
            sanity_check(service_data, dict())

    def test_rejects_wholesale_action_loss(self):
        service_data = dict()
        for index in range(MIN_SERVICES):
            service_data.update(
                _deployed("svc{}".format(index), "Service {}".format(index), ["Keep"])
            )
        deployed = dict(service_data)
        deployed.update(
            _deployed("gone", "Gone", ["A{}".format(i) for i in range(100)])
        )

        with self.assertRaises(RuntimeError):
            sanity_check(service_data, deployed)

    def test_accepts_ordinary_churn(self):
        service_data = dict()
        for index in range(MIN_SERVICES):
            service_data.update(
                _deployed("svc{}".format(index), "Service {}".format(index), ["Keep"])
            )
        deployed = dict(service_data)
        deployed.update(_deployed("svc0", "Service 0", ["Keep", "Retired"]))

        sanity_check(service_data, deployed)


class UpdatesAvailableTest(unittest.TestCase):
    def test_no_changes(self):
        deployed = _deployed("sqs", "SQS", ["PurgeQueue"])
        assert updates_available(dict(deployed), deployed) is False

    def test_added_action(self):
        deployed = _deployed("sqs", "SQS", ["PurgeQueue"])
        current = _deployed("sqs", "SQS", ["PurgeQueue", "SendMessage"])
        assert updates_available(current, deployed) is True

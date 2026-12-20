import json
import logging
import unittest

from aws_docs_reference import ServiceDocs
from service import Service
from service_action import ServiceAction, calculate_action_group

logging.basicConfig(
    level=logging.DEBUG, format="%(asctime)s - %(levelname)s - %(message)s"
)


def _properties(**overrides):
    properties = dict(
        IsList=False, IsPermissionManagement=False, IsTaggingOnly=False, IsWrite=False
    )
    properties.update(overrides)
    return properties


class ServiceActionTest(unittest.TestCase):
    def setUp(self):
        self.body = dict(
            Name="PurgeQueue",
            ActionConditionKeys=["aws:ResourceTag/${TagKey}", "a4b:amazonId"],
            Annotations=dict(Properties=_properties(IsWrite=True)),
        )
        self.docs = ServiceDocs("Amazon Simple Queue Service")
        self.docs.actions = {
            "purgequeue": (
                "Grants permission to delete the messages in a queue",
                "https://docs.aws.amazon.com/AWSSimpleQueueService/latest/APIReference/API_PurgeQueue.html",
            )
        }

    def test(self):
        expected = dict(
            description="Grants permission to delete the messages in a queue",
            aws_action_groups=["ReadWrite"],
            calculated_action_group="Write",
            condition_keys=["a4b:amazonId", "aws:ResourceTag/${TagKey}"],
            docs=dict(
                api_doc="",
                doc_page_rel="https://docs.aws.amazon.com/AWSSimpleQueueService/latest/APIReference/API_PurgeQueue.html",
                doc_page="",
            ),
        )
        expected = json.dumps(expected, sort_keys=True, indent=2)

        action = ServiceAction(self.body, docs=self.docs)
        response = json.dumps(action.toJSON(), sort_keys=True, indent=2)
        assert expected == response

    def test_action_is_attached_to_its_service(self):
        reference = dict(Name="sqs", ServiceName="SQS", Actions=[self.body])
        service = Service(reference, docs=self.docs).toJSON()

        assert list(service["actions"]) == ["PurgeQueue"]
        assert service["actions"]["PurgeQueue"]["calculated_action_group"] == "Write"

    def test_legacy_doc_fields_are_carried_forward(self):
        legacy = dict(
            description="Remove all entries from Queue",
            docs=dict(
                api_doc="",
                doc_page="${ConceptsDocRoot}purge-queue.html",
                doc_page_rel="https://docs.aws.amazon.com/stale.html",
            ),
        )
        action = ServiceAction(self.body, docs=self.docs, legacy=legacy).toJSON()

        # Scraped values win where we have them...
        assert (
            action["description"]
            == "Grants permission to delete the messages in a queue"
        )
        assert action["docs"]["doc_page_rel"].endswith("API_PurgeQueue.html")
        # ...and the templated field AWS no longer publishes is preserved.
        assert action["docs"]["doc_page"] == "${ConceptsDocRoot}purge-queue.html"

    def test_falls_back_to_legacy_when_docs_are_missing(self):
        legacy = dict(
            description="Remove all entries from Queue",
            docs=dict(api_doc="", doc_page="", doc_page_rel="https://example.test/"),
        )
        action = ServiceAction(self.body, docs=None, legacy=legacy).toJSON()

        assert action["description"] == "Remove all entries from Queue"
        assert action["docs"]["doc_page_rel"] == "https://example.test/"

    def test_undocumented_new_action(self):
        action = ServiceAction(self.body).toJSON()

        assert action["description"] == ""
        assert action["docs"] == dict(api_doc="", doc_page="", doc_page_rel="")
        assert action["calculated_action_group"] == "Write"


class CalculateActionGroupTest(unittest.TestCase):
    """The access-level decision tree, which drives `categories_for_actions`."""

    def test_permissions_wins_over_everything(self):
        assert (
            calculate_action_group(
                _properties(IsPermissionManagement=True, IsWrite=True, IsList=True)
            )
            == "Permissions"
        )

    def test_list(self):
        assert calculate_action_group(_properties(IsList=True)) == "List"

    def test_read_is_the_absence_of_write(self):
        assert calculate_action_group(_properties()) == "Read"

    def test_tagging(self):
        assert (
            calculate_action_group(_properties(IsWrite=True, IsTaggingOnly=True))
            == "Tagging"
        )

    def test_write(self):
        assert calculate_action_group(_properties(IsWrite=True)) == "Write"

    def test_missing_annotations_read_as_read(self):
        assert calculate_action_group({}) == "Read"

    def test_groups_match_the_categories_policyuniverse_documents(self):
        from service_action import ACTION_GROUPS

        from policyuniverse.action_categories import translate_aws_action_groups

        for category, groups in ACTION_GROUPS.items():
            assert translate_aws_action_groups(groups) == category

import json
import logging
import unittest

from aws_docs_reference import ServiceDocs
from service import Service, derive_arn_format

logging.basicConfig(
    level=logging.DEBUG, format="%(asctime)s - %(levelname)s - %(message)s"
)

GUIDE = "https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/"
API_REFERENCE = "https://docs.aws.amazon.com/AWSSimpleQueueService/latest/APIReference/"
AUTHZ = GUIDE + "sqs-authentication-and-access-control.html"


class ServiceTest(unittest.TestCase):
    def setUp(self):
        self.reference = {
            "Name": "sqs",
            "ServiceName": "SQS",
            "Actions": [],
            "Resources": [
                {
                    "Name": "queue",
                    "ARNFormats": [
                        "arn:${Partition}:sqs:${Region}:${Account}:${QueueName}"
                    ],
                }
            ],
        }
        self.docs = ServiceDocs("Amazon Simple Queue Service")
        self.docs.concepts_doc_root = GUIDE
        self.docs.api_reference_doc_page = API_REFERENCE
        self.docs.authz_doc_page = AUTHZ

    def test(self):
        expected = dict(
            prefix="sqs",
            description="Amazon Simple Queue Service",
            arn_format="arn:${Partition}:sqs:${Region}:${Account}:${ResourceType}/${ResourceName}",
            arn_regex="^arn:${Partition}:sqs:.+:.+:.+",
            docs=dict(
                actions_doc_root=API_REFERENCE,
                authz_doc_page=AUTHZ,
                concepts_doc_root=GUIDE,
                context_keys_doc_root=GUIDE,
                api_detail_root="",
                api_doc_root="",
                api_reference_doc_page=API_REFERENCE,
            ),
            actions=dict(),
        )
        expected = json.dumps(expected, sort_keys=True, indent=2)

        my_service = Service(self.reference, docs=self.docs)
        response = json.dumps(my_service.toJSON(), sort_keys=True, indent=2)
        assert expected == response

    def test_legacy_fields_are_carried_forward(self):
        """Fields no public source publishes come from the shipped data.json."""
        legacy = dict(
            prefix="sqs",
            description="Amazon SQS",
            arn_format="arn:aws:sqs:${Region}:${AccountID}:${QueueName}",
            arn_regex="^arn:aws:sqs:.+",
            docs=dict(
                actions_doc_root="",
                authz_doc_page="",
                concepts_doc_root="",
                context_keys_doc_root="https://docs.aws.amazon.com/sqs/keys.html",
                api_detail_root="",
                api_doc_root="",
                api_reference_doc_page="",
            ),
            actions=dict(),
        )

        my_service = Service(self.reference, docs=self.docs, legacy=legacy).toJSON()

        # The legacy ARN strings win; AWS no longer publishes a replacement.
        assert (
            my_service["arn_format"]
            == "arn:aws:sqs:${Region}:${AccountID}:${QueueName}"
        )
        assert my_service["arn_regex"] == "^arn:aws:sqs:.+"
        assert (
            my_service["docs"]["context_keys_doc_root"]
            == "https://docs.aws.amazon.com/sqs/keys.html"
        )
        # Scraped documentation wins over the stale legacy copy.
        assert my_service["description"] == "Amazon Simple Queue Service"

    def test_description_falls_back_to_display_name(self):
        my_service = Service(self.reference).toJSON()
        assert my_service["description"] == "SQS"
        assert my_service["docs"]["actions_doc_root"] == ""


class DeriveArnFormatTest(unittest.TestCase):
    def test_regional_account_scoped_service(self):
        resources = [
            {
                "ARNFormats": [
                    "arn:${Partition}:kms:${Region}:${Account}:alias/${Alias}"
                ]
            },
            {"ARNFormats": ["arn:${Partition}:kms:${Region}:${Account}:key/${KeyId}"]},
        ]
        assert derive_arn_format("kms", resources) == (
            "arn:${Partition}:kms:${Region}:${Account}:${ResourceType}/${ResourceName}",
            "^arn:${Partition}:kms:.+:.+:.+",
        )

    def test_global_service_without_region_or_account(self):
        resources = [
            {"ARNFormats": ["arn:${Partition}:s3:::${BucketName}"]},
            {"ARNFormats": ["arn:${Partition}:s3:::${BucketName}/${ObjectName}"]},
        ]
        assert derive_arn_format("s3", resources) == (
            "arn:${Partition}:s3:::${ResourceType}/${ResourceName}",
            "^arn:${Partition}:s3:::.+",
        )

    def test_colon_separated_service(self):
        resources = [
            {
                "ARNFormats": [
                    "arn:${Partition}:lambda:${Region}:${Account}:function:${FunctionName}"
                ]
            },
        ]
        arn_format, _ = derive_arn_format("lambda", resources)
        assert arn_format == (
            "arn:${Partition}:lambda:${Region}:${Account}:${ResourceType}:${ResourceName}"
        )

    def test_resources_owned_by_other_services_are_ignored(self):
        resources = [
            {
                "ARNFormats": [
                    "arn:${Partition}:eks:${Region}:${Account}:cluster/${Name}"
                ]
            },
            {
                "ARNFormats": [
                    "arn:${Partition}:aps:${Region}:${Account}:workspace/${Id}"
                ]
            },
        ]
        arn_format, _ = derive_arn_format("aps", resources)
        assert arn_format.startswith("arn:${Partition}:aps:")

    def test_service_without_resources(self):
        assert derive_arn_format("sts", []) == ("", "")

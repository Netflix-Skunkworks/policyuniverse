"""Model for an AWS service and the permissions it defines."""

from collections import Counter

from service_action import ServiceAction


def _segment(arn_format, index):
    parts = arn_format.split(":", 5)
    return parts[index] if len(parts) > index else ""


def _modal(values, default=""):
    counted = Counter(values)
    return counted.most_common(1)[0][0] if counted else default


def derive_arn_format(prefix, resources):
    """Build a representative ARN format from the service's resource types.

    `data.json` has always carried one ARN format and one ARN regex per
    service. AWS stopped publishing those; the Service Reference API publishes
    a precise ARN format per *resource type* instead. Generalise them back into
    the single-string shape, following the conventions of the values AWS used
    to hand us: ``${Partition}`` for the partition, and an empty region or
    account segment for services that never use one.

    Returns:
        tuple: ``(arn_format, arn_regex)``, or ``("", "")`` when the service
        defines no resource types.
    """
    arn_formats = [
        arn for resource in resources for arn in resource.get("ARNFormats", [])
    ]
    # Many services reference resources owned by other services. Only the ones
    # in this service's own namespace describe its ARN shape.
    own = [arn for arn in arn_formats if _segment(arn, 2) == prefix] or arn_formats
    if not own:
        return "", ""

    namespace = _modal([_segment(arn, 2) for arn in own], prefix)
    region = "${Region}" if _modal([_segment(arn, 3) for arn in own]) else ""
    account = "${Account}" if _modal([_segment(arn, 4) for arn in own]) else ""
    separator = _modal([":" if ":" in _segment(arn, 5) else "/" for arn in own], "/")

    arn_format = (
        "arn:${{Partition}}:{}:{}:{}:${{ResourceType}}{}${{ResourceName}}".format(
            namespace, region, account, separator
        )
    )
    arn_regex = "^arn:${{Partition}}:{}:{}:{}:.+".format(
        namespace, ".+" if region else "", ".+" if account else ""
    )
    return arn_format, arn_regex


class Service:
    """Stores data on an AWS service.

    Args:
        body (dict): one service document from the Service Reference API.
        docs (ServiceDocs): documentation scraped from the Service
            Authorization Reference, or None when the scrape did not cover
            this service.
        legacy (dict): this service's entry in the currently shipped
            data.json, or None when the service is new. Used to carry forward
            fields no public source publishes any more.
    """

    def __init__(self, body, docs=None, legacy=None):
        legacy = legacy or {}
        legacy_docs = legacy.get("docs", {})
        legacy_actions = legacy.get("actions", {})
        # data.json keys actions by their canonical name; legacy lookups have
        # to be case-insensitive because AWS occasionally re-cases an action.
        legacy_by_name = {name.lower(): value for name, value in legacy_actions.items()}

        self.service_name = body["Name"]
        self.display_name = body.get("ServiceName") or self.service_name
        self.description = (
            (docs.description if docs else "")
            or legacy.get("description", "")
            or self.display_name
        )

        arn_format, arn_regex = derive_arn_format(
            self.service_name, body.get("Resources", [])
        )
        # The legacy values came from AWS and describe the same static ARN
        # shapes, so prefer them where we have them and only fall back to a
        # derived value for services we have never shipped before.
        self.arn_format = legacy.get("arn_format") or arn_format
        self.arn_regex = legacy.get("arn_regex") or arn_regex

        self.api_reference_doc_page = (
            docs.api_reference_doc_page if docs else ""
        ) or legacy_docs.get("api_reference_doc_page", "")
        self.actions_doc_root = (
            docs.actions_doc_root if docs else ""
        ) or legacy_docs.get("actions_doc_root", "")
        self.authz_doc_page = (docs.authz_doc_page if docs else "") or legacy_docs.get(
            "authz_doc_page", ""
        )
        self.concepts_doc_root = (
            docs.concepts_doc_root if docs else ""
        ) or legacy_docs.get("concepts_doc_root", "")
        # No public source publishes these three. Carry forward what we have;
        # the context keys root has always defaulted to the concepts root.
        self.context_keys_doc_root = (
            legacy_docs.get("context_keys_doc_root") or self.concepts_doc_root
        )
        self.api_detail_root = legacy_docs.get("api_detail_root", "")
        self.api_doc_root = legacy_docs.get("api_doc_root", "")

        self.actions = dict()
        for action_body in body.get("Actions", []):
            action = ServiceAction(
                action_body,
                docs=docs,
                legacy=legacy_by_name.get(action_body["Name"].lower()),
            )
            self.actions[action.action_name] = action

    def toJSON(self):
        """Actually returns a dict."""
        return dict(
            prefix=self.service_name,
            description=self.description,
            arn_format=self.arn_format,
            arn_regex=self.arn_regex,
            docs=dict(
                actions_doc_root=self.actions_doc_root,
                authz_doc_page=self.authz_doc_page,
                concepts_doc_root=self.concepts_doc_root,
                context_keys_doc_root=self.context_keys_doc_root,
                api_detail_root=self.api_detail_root,
                api_doc_root=self.api_doc_root,
                api_reference_doc_page=self.api_reference_doc_page,
            ),
            actions={
                name: action.toJSON() for name, action in sorted(self.actions.items())
            },
        )

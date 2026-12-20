"""Model for a single IAM permission."""

# AWS used to hand the console a list of overlapping group names per action.
# The Service Reference API instead publishes independent boolean properties.
# `policyuniverse.action_categories` still documents and consumes the group
# names, so rebuild them from the properties. Every combination AWS has ever
# emitted is one of these five.
ACTION_GROUPS = {
    "Permissions": ["Permissions"],
    "List": ["ListOnly", "ReadOnly", "ReadWrite"],
    "Read": ["ReadOnly", "ReadWrite"],
    "Tagging": ["ReadWrite", "Tagging"],
    "Write": ["ReadWrite"],
}


def calculate_action_group(properties):
    """Reduce the Service Reference access-level booleans to one category.

    This is the same decision tree as
    `policyuniverse.action_categories.translate_aws_action_groups`, expressed
    against the properties AWS publishes today:

    - ``IsPermissionManagement``: the action modifies permissions.
    - ``IsList``: the action lists resources (a subcategory of read-only).
    - ``IsWrite``: the action mutates. An action that is neither write nor
      list is read-only.
    - ``IsTaggingOnly``: the action's only mutation is to tags.
    """
    if properties.get("IsPermissionManagement"):
        return "Permissions"
    if properties.get("IsList"):
        return "List"
    if not properties.get("IsWrite"):
        return "Read"
    if properties.get("IsTaggingOnly"):
        return "Tagging"
    return "Write"


class ServiceAction:
    """Stores data on an AWS service permission.

    Args:
        body (dict): one entry from a Service Reference document's ``Actions``.
        docs (ServiceDocs): scraped documentation for the owning service, or
            None when the scrape did not cover it.
        legacy (dict): this action's entry in the currently shipped data.json,
            or None when the action is new. Used to carry forward the two
            documentation fields no public source publishes any more.
    """

    def __init__(self, body, docs=None, legacy=None):
        legacy = legacy or {}
        legacy_docs = legacy.get("docs", {})

        self.action_name = body["Name"]
        self.condition_keys = sorted(body.get("ActionConditionKeys", []))

        properties = body.get("Annotations", {}).get("Properties", {})
        self.calculated_action_group = calculate_action_group(properties)
        self.action_groups = ACTION_GROUPS[self.calculated_action_group]

        self.description = (
            docs.action_description(self.action_name) if docs else ""
        ) or legacy.get("description", "")
        self.doc_page_rel = (
            docs.action_doc_page_rel(self.action_name) if docs else ""
        ) or legacy_docs.get("doc_page_rel", "")

        # Neither the Service Reference API nor the published documentation
        # exposes these. They were nearly always empty, so carry forward
        # whatever we already shipped rather than dropping the keys.
        self.api_doc = legacy_docs.get("api_doc", "")
        self.doc_page = legacy_docs.get("doc_page", "")

    def toJSON(self):
        """Actually returns a dict."""
        return dict(
            description=self.description,
            aws_action_groups=list(self.action_groups),
            calculated_action_group=self.calculated_action_group,
            docs=dict(
                api_doc=self.api_doc,
                doc_page_rel=self.doc_page_rel,
                doc_page=self.doc_page,
            ),
            condition_keys=self.condition_keys,
        )

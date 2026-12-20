import unittest

from aws_docs_reference import ServiceDocs, parse_page

# Trimmed from
# https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazons3.html
# Keep the real whitespace and nesting: the parser has to survive both.
PAGE = """
<h1 class="topictitle" id="list_s3">Actions, resources, and condition keys for Amazon S3</h1>
<p>References:</p>
<ul class="itemizedlist"><li class="listitem">
    <p>Learn how to
      <a href="https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html">configure this service</a>.</p>
  </li><li class="listitem">
    <p>View a list of the <a href="https://docs.aws.amazon.com/AmazonS3/latest/API/">API operations available for
        this service</a>.</p>
  </li><li class="listitem">
    <p>Learn how to secure this service and its resources by
      <a href="https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-control-overview.html">using IAM</a>
      permission policies.</p>
  </li></ul>

<h2 id="list_s3-operations">API operations defined by Amazon S3</h2>
<table id="d0e1"><thead><tr><th>Operation</th><th>IAM action</th></tr></thead>
    <tr>
      <td rowspan="1" tabindex="-1"><p>
          <span id="list_s3-operation-s3-AbortMultipartUpload"></span>
        AbortMultipartUpload
      </p></td>
      <td tabindex="-1"><p><a href="#list_s3-action-AbortMultipartUpload">s3:AbortMultipartUpload</a></p></td>
    </tr>
</table>

<h2 id="list_s3-actions-as-permissions">Actions defined by Amazon S3</h2>
<table id="d0e2"><thead><tr><th>Actions</th><th>Description</th><th>Resource types</th></tr></thead>
    <tr>
      <td rowspan="2" tabindex="-1">
        <p>
          <span id="list_s3-action-AbortMultipartUpload"></span>
            <a href="https://docs.aws.amazon.com/AmazonS3/latest/API/API_AbortMultipartUpload.html">AbortMultipartUpload</a>
        </p>
      </td>
      <td rowspan="2" tabindex="-1"><p>Grants permission to abort a multipart upload</p></td>
      <td tabindex="-1"><p><a href="#list_s3-resource-accesspointobject">accesspointobject</a></p></td>
    </tr>
    <tr>
      <td tabindex="-1"><p><a href="#list_s3-resource-object">object</a></p></td>
    </tr>
    <tr>
      <td rowspan="1" tabindex="-1">
        <p>
          <span id="list_s3-action-GetObject"></span>
            <a href="https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html">GetObject</a>
        </p>
      </td>
      <td rowspan="1" tabindex="-1"><p>Grants permission to retrieve objects from Amazon&nbsp;S3</p></td>
      <td tabindex="-1"><p><a href="#list_s3-resource-object">object*</a></p></td>
    </tr>
</table>

<h2 id="list_s3-permission-only-actions">Permission-only actions for Amazon S3</h2>
<table id="d0e3"><thead><tr><th>Actions</th><th>Description</th><th>Resource types</th></tr></thead>
    <tr>
      <td rowspan="1" tabindex="-1">
        <p>
          <span id="list_s3-action-InitiateReplication"></span>
        </p>
      </td>
      <td rowspan="1" tabindex="-1"><p>Grants permission to initiate the replication process</p></td>
      <td tabindex="-1"><p><a href="#list_s3-resource-object">object*</a></p></td>
    </tr>
</table>
"""


class ParsePageTest(unittest.TestCase):
    def setUp(self):
        self.docs = parse_page(PAGE, description="Amazon S3")

    def test_reference_links(self):
        # The concepts root is the directory holding the linked welcome page.
        assert (
            self.docs.concepts_doc_root
            == "https://docs.aws.amazon.com/AmazonS3/latest/userguide/"
        )
        assert (
            self.docs.api_reference_doc_page
            == "https://docs.aws.amazon.com/AmazonS3/latest/API/"
        )
        assert self.docs.actions_doc_root == self.docs.api_reference_doc_page
        assert (
            self.docs.authz_doc_page
            == "https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-control-overview.html"
        )

    def test_actions_from_both_tables(self):
        assert set(self.docs.actions) == {
            "abortmultipartupload",
            "getobject",
            "initiatereplication",
        }

    def test_description_and_doc_link(self):
        assert (
            self.docs.action_description("AbortMultipartUpload")
            == "Grants permission to abort a multipart upload"
        )
        assert (
            self.docs.action_doc_page_rel("AbortMultipartUpload")
            == "https://docs.aws.amazon.com/AmazonS3/latest/API/API_AbortMultipartUpload.html"
        )

    def test_entities_are_unescaped(self):
        assert (
            self.docs.action_description("GetObject")
            == "Grants permission to retrieve objects from Amazon S3"
        )

    def test_action_without_a_documentation_link(self):
        assert self.docs.action_doc_page_rel("InitiateReplication") == ""
        assert self.docs.action_description("InitiateReplication")

    def test_the_operations_table_is_not_mistaken_for_an_action(self):
        # The operations table links *to* action anchors but defines none.
        assert self.docs.action_description("AbortMultipartUpload").startswith("Grants")

    def test_unknown_action(self):
        assert self.docs.action_description("NoSuchAction") == ""
        assert self.docs.action_doc_page_rel("NoSuchAction") == ""

    def test_unparseable_page_yields_no_actions(self):
        docs = parse_page("<html><body>Sorry, this page has moved.</body></html>")
        assert docs.actions == {}
        assert docs.description == ""


class MergeTest(unittest.TestCase):
    """Nine prefixes are documented across more than one reference page."""

    def test_merge_prefers_the_umbrella_name_and_unions_actions(self):
        first = ServiceDocs("AWS Marketplace Catalog")
        first.actions = {"describeentity": ("Describe an entity", "")}
        second = ServiceDocs("AWS Marketplace")
        second.actions = {"subscribe": ("Subscribe", "")}
        second.authz_doc_page = "https://example.test/iam.html"

        first.merge(second)

        assert first.description == "AWS Marketplace"
        assert set(first.actions) == {"describeentity", "subscribe"}
        assert first.authz_doc_page == "https://example.test/iam.html"

    def test_merge_does_not_clobber_links_it_already_has(self):
        first = ServiceDocs("AWS CloudFormation")
        first.authz_doc_page = "https://example.test/first.html"
        second = ServiceDocs("AWS Cloud Control API")
        second.authz_doc_page = "https://example.test/second.html"

        first.merge(second)

        assert first.authz_doc_page == "https://example.test/first.html"
        assert first.description == "AWS CloudFormation"

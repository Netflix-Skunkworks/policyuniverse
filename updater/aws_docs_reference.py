"""Best-effort scraper for the AWS Service Authorization Reference.

https://docs.aws.amazon.com/service-authorization/latest/reference/

The Service Reference API (see `aws_service_reference`) is authoritative for
which actions exist and what they do, but it does not publish the prose
descriptions or documentation links that `data.json` has always carried. Those
only exist in the published HTML, so this module parses it.

Everything here is deliberately fail-soft. A page that moves, renames a column
or stops parsing yields "no docs for this service" rather than an exception,
and `updater.py` then carries forward whatever the currently shipped
`data.json` already had for that service. A documentation change can slow the
descriptions down; it can no longer block a permissions update.
"""

import html as html_module
import json
import logging
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE_URL = "https://docs.aws.amazon.com/service-authorization/latest/reference/"
TOC_URL = BASE_URL + "toc-contents.json"
USER_AGENT = (
    "policyuniverse-updater (https://github.com/Netflix-Skunkworks/policyuniverse)"
)
TIMEOUT = 60
RETRIES = 3

logger = logging.getLogger(__name__)

# "AWS Billing Conductor (billingconductor)" -> name, prefixes.
# A handful of titles list several prefixes: "Amazon Foo (foo, foo-bar)".
_TOC_TITLE = re.compile(r"^(?P<name>.*?)\s+\((?P<prefixes>[^()]+)\)$")

# Each row of the "Actions defined by ..." and "Permission-only actions"
# tables opens with an anchor span naming the action, optionally followed by a
# link to the action's API documentation. The next cell holds the description.
_ACTION_ROW = re.compile(
    r'<span id="list_[^"]*?-action-(?P<name>[^"]+?)"\s*>\s*</span>'
    r"(?P<name_cell>.*?)</td>\s*<td[^>]*>(?P<description_cell>.*?)</td>",
    re.DOTALL,
)

_FIRST_LINK = re.compile(r'<a\s+[^>]*href="(?P<href>[^"]+)"', re.DOTALL)
_ANY_LINK = re.compile(
    r'<a\s+[^>]*href="(?P<href>https?://[^"]+)"[^>]*>(?P<text>.*?)</a>', re.DOTALL
)
_TAG = re.compile(r"<[^>]+>")

# The "References" list at the top of every page. We match on the link text
# because the order of the bullets is not stable across services.
_REFERENCE_LINKS = (
    ("concepts_doc_root", "configure this service"),
    ("api_reference_doc_page", "api operations available for this service"),
    ("authz_doc_page", "using iam"),
)


def _strip_tags(fragment):
    """Turn an HTML fragment into collapsed, unescaped plain text."""
    return " ".join(html_module.unescape(_TAG.sub(" ", fragment)).split())


def _get(url, timeout=TIMEOUT, retries=RETRIES):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last_error = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read().decode("utf-8", "replace")
        except Exception as error:  # noqa: BLE001 - retry anything transient
            last_error = error
            logger.warning(
                "Attempt %d/%d failed for %s: %s", attempt + 1, retries, url, error
            )
    raise RuntimeError("Could not fetch {}: {}".format(url, last_error))


class ServiceDocs:
    """Documentation scraped for a single service prefix."""

    def __init__(self, description=""):
        self.description = description
        self.concepts_doc_root = ""
        self.api_reference_doc_page = ""
        self.authz_doc_page = ""
        self.actions = dict()  # lowercased action name -> (description, doc_page_rel)

    @property
    def actions_doc_root(self):
        """`data.json` has always held the same value in both fields."""
        return self.api_reference_doc_page

    def action_description(self, action_name):
        return self.actions.get(action_name.lower(), ("", ""))[0]

    def action_doc_page_rel(self, action_name):
        return self.actions.get(action_name.lower(), ("", ""))[1]

    def merge(self, other):
        """Fold in a second page documenting the same prefix.

        Nine prefixes (``aws-marketplace``, ``cloudformation``, ...) are split
        across several reference pages. Keep the shortest service name, which
        is reliably the umbrella one ("AWS Marketplace" over "AWS Marketplace
        Catalog"), and take any link or action the first page lacked.
        """
        if other.description and (
            not self.description or len(other.description) < len(self.description)
        ):
            self.description = other.description
        for field in ("concepts_doc_root", "api_reference_doc_page", "authz_doc_page"):
            if not getattr(self, field):
                setattr(self, field, getattr(other, field))
        for name, docs in other.actions.items():
            self.actions.setdefault(name, docs)
        return self


def parse_page(page_html, description=""):
    """Parse one Service Authorization Reference page into a `ServiceDocs`."""
    docs = ServiceDocs(description)

    for href, text in _ANY_LINK.findall(page_html):
        label = _strip_tags(text).lower()
        for field, expected in _REFERENCE_LINKS:
            if label.startswith(expected) and not getattr(docs, field):
                setattr(docs, field, href)

    # `concepts_doc_root` is a directory in `data.json`, but the page links to
    # a specific welcome/overview page inside it.
    if docs.concepts_doc_root:
        docs.concepts_doc_root = docs.concepts_doc_root.rsplit("/", 1)[0] + "/"

    for match in _ACTION_ROW.finditer(page_html):
        name = html_module.unescape(match.group("name"))
        description_text = _strip_tags(match.group("description_cell"))
        link = _FIRST_LINK.search(match.group("name_cell"))
        doc_page_rel = link.group("href") if link else ""
        if doc_page_rel.startswith("#"):  # intra-page anchor, not documentation
            doc_page_rel = ""
        docs.actions.setdefault(name.lower(), (description_text, doc_page_rel))

    return docs


def fetch_toc():
    """Map each service prefix to the reference pages that document it.

    Returns:
        dict: ``{"s3": [("Amazon S3", "list_amazons3.html")], ...}``
    """
    toc = json.loads(_get(TOC_URL))

    def walk(nodes):
        for node in nodes:
            yield node
            for child in walk(node.get("contents", [])):
                yield child

    pages = dict()
    for node in walk(toc.get("contents", [])):
        href = node.get("href", "")
        if not href.startswith("list_"):
            continue
        match = _TOC_TITLE.match(node.get("title", ""))
        if not match:
            logger.warning("Could not read a service prefix from %r", node.get("title"))
            continue
        for prefix in re.split(r"[,;]\s*", match.group("prefixes")):
            pages.setdefault(prefix.strip(), []).append(
                (match.group("name"), BASE_URL + href)
            )
    return pages


def fetch_all(max_workers=16):
    """Scrape documentation for every service, keyed by service prefix.

    Never raises: a total failure returns an empty mapping and the caller falls
    back to the documentation already in `data.json`.
    """
    try:
        pages = fetch_toc()
    except Exception as error:  # noqa: BLE001 - docs are best-effort
        logger.error(
            "Could not read the Service Authorization Reference TOC: %s", error
        )
        return dict()

    jobs = [
        (prefix, name, url)
        for prefix, entries in pages.items()
        for name, url in entries
    ]
    logger.info("Scraping %d reference pages for %d services", len(jobs), len(pages))

    def scrape(job):
        prefix, name, url = job
        try:
            return prefix, parse_page(_get(url), description=name)
        except Exception as error:  # noqa: BLE001 - docs are best-effort
            logger.error("Could not parse %s: %s", url, error)
            return prefix, None

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        results = list(pool.map(scrape, jobs))

    documented = dict()
    for prefix, docs in results:
        if docs is None:
            continue
        if prefix in documented:
            documented[prefix].merge(docs)
        else:
            documented[prefix] = docs

    empty = [prefix for prefix, docs in documented.items() if not docs.actions]
    if empty:
        logger.warning(
            "No actions parsed for %d services: %s", len(empty), sorted(empty)
        )

    return documented

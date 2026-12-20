"""Client for the AWS Service Reference API.

https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_service-reference.html

AWS publishes one JSON document per service listing every IAM action, the
condition keys each action supports, the resource types it acts on, and
access-level annotations. The endpoint is public, unauthenticated, versioned
and officially supported, which makes it a far more durable source than the
authenticated IAM console endpoints this updater used to drive through a
headless browser.
"""

import json
import logging
import urllib.request
from concurrent.futures import ThreadPoolExecutor

INDEX_URL = "https://servicereference.us-east-1.amazonaws.com/"
USER_AGENT = (
    "policyuniverse-updater (https://github.com/Netflix-Skunkworks/policyuniverse)"
)
TIMEOUT = 60
RETRIES = 3

logger = logging.getLogger(__name__)


def _get_json(url, timeout=TIMEOUT, retries=RETRIES):
    """GET a URL and decode it as JSON, retrying on transient failures."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last_error = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception as error:  # noqa: BLE001 - retry anything transient
            last_error = error
            logger.warning(
                "Attempt %d/%d failed for %s: %s", attempt + 1, retries, url, error
            )
    raise RuntimeError("Could not fetch {}: {}".format(url, last_error))


def fetch_index():
    """Return the list of services AWS currently publishes.

    Each entry looks like::

        {"service": "s3", "serviceName": "S3",
         "url": "https://.../v1/s3/s3.json", "modified": 1792604720}
    """
    index = _get_json(INDEX_URL)
    if not isinstance(index, list) or not index:
        raise RuntimeError("Service reference index was empty or malformed")
    return index


def fetch_all(max_workers=16):
    """Fetch every service document, keyed by service prefix.

    Returns:
        dict: ``{"s3": {"Name": "s3", "Actions": [...], ...}, ...}``
    """
    index = fetch_index()
    logger.info("Service reference index lists %d services", len(index))

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        documents = list(pool.map(lambda entry: _get_json(entry["url"]), index))

    services = dict()
    for entry, document in zip(index, documents):
        # The index and the document agree on the prefix, but the index is the
        # one AWS guarantees is unique, so prefer it.
        prefix = entry["service"]
        document.setdefault("Name", prefix)
        document.setdefault("ServiceName", entry.get("serviceName", prefix))
        services[prefix] = document

    return services

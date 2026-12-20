"""Regenerate `policyuniverse/data.json` from public AWS sources.

Actions, access levels and condition keys come from the AWS Service Reference
API, which is public, unauthenticated and officially supported. Descriptions
and documentation links come from a best-effort scrape of the Service
Authorization Reference; when that scrape comes up short the previous
`data.json` values are carried forward, so documentation changes cannot block
a permissions update.
"""

import argparse
import json
import logging
import sys

import aws_docs_reference
import aws_service_reference
from service import Service

OUTPUT_FILE = "output_formatted.json"

# Refuse to write a file this far below what we already ship. AWS deprecates
# services and retires actions, but never in bulk, so a large drop means a
# source changed shape rather than a real removal.
MIN_SERVICES = 400
MAX_ACTION_LOSS_RATIO = 0.05

logger = logging.getLogger(__name__)


def build_service_data(reference, documentation, deployed_data):
    """Combine the two sources into the `data.json` structure.

    Args:
        reference (dict): prefix -> Service Reference document.
        documentation (dict): prefix -> ServiceDocs (may be missing entries).
        deployed_data (dict): the currently shipped data.json.

    Returns:
        dict: display name -> service body.
    """
    legacy_by_prefix = {body["prefix"]: body for body in deployed_data.values()}

    services = []
    for prefix, body in sorted(reference.items()):
        services.append(
            Service(
                body,
                docs=documentation.get(prefix),
                legacy=legacy_by_prefix.get(prefix),
            )
        )

    # data.json is keyed by display name. AWS currently keeps those unique,
    # but disambiguate rather than silently dropping a service if that changes.
    seen = dict()
    for service in services:
        seen.setdefault(service.display_name, []).append(service)

    output = dict()
    for display_name, matches in seen.items():
        if len(matches) == 1:
            output[display_name] = matches[0].toJSON()
            continue
        logger.warning(
            "Display name %r is shared by %s",
            display_name,
            [service.service_name for service in matches],
        )
        for service in matches:
            key = "{} ({})".format(display_name, service.service_name)
            output[key] = service.toJSON()

    return output


def _action_set(service_data):
    return {
        "{}:{}".format(body["prefix"], action.lower())
        for body in service_data.values()
        for action in body["actions"]
    }


def sanity_check(service_data, deployed_data):
    """Raise if the newly built data looks structurally wrong."""
    if len(service_data) < MIN_SERVICES:
        raise RuntimeError(
            "Only {} services were built, expected at least {}".format(
                len(service_data), MIN_SERVICES
            )
        )

    deployed_actions = _action_set(deployed_data)
    lost = deployed_actions - _action_set(service_data)
    if deployed_actions and len(lost) / len(deployed_actions) > MAX_ACTION_LOSS_RATIO:
        raise RuntimeError(
            "{} of {} deployed actions are missing from the new data "
            "({:.1%}), which is more than the {:.0%} we tolerate".format(
                len(lost),
                len(deployed_actions),
                len(lost) / len(deployed_actions),
                MAX_ACTION_LOSS_RATIO,
            )
        )


def _print_updated_actions(service, actions, verb):
    """Prints any added/removed actions."""
    if actions:
        print('**Service "{service}" {verb}:**'.format(service=service, verb=verb))
        for action in sorted(list(actions)):
            print("- {action}".format(action=action))
        print("")


def updates_available(service_data, deployed_data):
    """Summarise the difference against the data we currently ship.

    The output becomes the body of the automated pull request, so it is
    written for a human reviewer.
    """
    if deployed_data == service_data:
        print("No changes whatsoever.")
        return False

    services_added = set(service_data.keys()) - set(deployed_data.keys())
    services_removed = set(deployed_data.keys()) - set(service_data.keys())

    if services_added:
        print("**Services Added:**   ", sorted(list(services_added)))
    if services_removed:
        print("**Services Removed:** ", sorted(list(services_removed)))

    services_in_both = set(service_data.keys()).intersection(set(deployed_data.keys()))

    # Now lets look at the actions under each service
    actions_modified = False
    for service in sorted(services_in_both):
        service_body = service_data[service]

        old_actions = set(deployed_data[service].get("actions").keys())
        new_actions = set(service_body.get("actions").keys())

        actions_added = new_actions - old_actions
        actions_removed = old_actions - new_actions

        _print_updated_actions(service, actions_added, "Added")
        _print_updated_actions(service, actions_removed, "Removed")

        if actions_added or actions_removed:
            actions_modified = True

    if services_added or services_removed or actions_modified:
        return True

    # This could be a category or a doc change or a regex change as well.
    print(
        "Dicts don't match but no service/action changes found. Maybe a doc URL or Regex or Action Category?"
    )
    return True


def gather_data(skip_docs=False):
    """Fetch both public sources."""
    reference = aws_service_reference.fetch_all()
    logger.info("Fetched %d services from the Service Reference API", len(reference))

    if skip_docs:
        logger.info("Skipping the documentation scrape")
        return reference, dict()

    documentation = aws_docs_reference.fetch_all()
    logger.info("Scraped documentation for %d services", len(documentation))
    return reference, documentation


def main(argv=None):
    """Gather Data, Parse Data, Format Data, Save to disk."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-docs",
        action="store_true",
        help="Skip the documentation scrape and carry forward the descriptions "
        "and doc links already in data.json.",
    )
    parser.add_argument(
        "--output", default=OUTPUT_FILE, help="Where to write the generated data."
    )
    args = parser.parse_args(argv)

    # Logs go to stderr so that stdout stays a clean pull request body.
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )

    from policyuniverse import service_data as deployed_data

    reference, documentation = gather_data(skip_docs=args.skip_docs)
    service_data = build_service_data(reference, documentation, deployed_data)

    sanity_check(service_data, deployed_data)
    updates_available(service_data, deployed_data)

    with open(args.output, "w") as outfile:
        json.dump(service_data, outfile, indent=2, sort_keys=True)
        outfile.write("\n")


if __name__ == "__main__":
    main()

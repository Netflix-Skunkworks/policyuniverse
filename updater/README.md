# PolicyUniverse Updater

Regenerates [`policyuniverse/data.json`](../policyuniverse/data.json) — every
AWS service, every IAM action, its access level and its condition keys.

A GitHub Action runs this daily and opens a pull request when AWS has changed
something. You can also run it yourself:

```bash
pip install -e .          # from the repository root
cd updater
python updater.py         # writes output_formatted.json
```

There are no dependencies beyond the standard library and `policyuniverse`
itself, and no AWS account or credentials are required.

## Where the data comes from

| Source | Provides | Authoritative for |
| ------ | -------- | ----------------- |
| [Service Reference API](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_service-reference.html) | `servicereference.us-east-1.amazonaws.com` | Services, actions, access levels, condition keys, resource ARN formats |
| [Service Authorization Reference](https://docs.aws.amazon.com/service-authorization/latest/reference/) | Published HTML documentation | Service and action descriptions, documentation links |

The Service Reference API is public, unauthenticated, versioned and officially
supported. It replaces the previous approach, which signed into the AWS
Console with federated credentials and drove the undocumented
`/iam/api/services` endpoints through PhantomJS — an arrangement that broke
every time AWS touched the console.

The second source exists only because the API does not publish prose
descriptions or documentation links, which `data.json` has always carried.
Scraping HTML is inherently brittle, so it is treated as an enrichment pass
rather than a dependency:

- A page that fails to fetch or parse is logged and skipped.
- Any field it does not supply falls back to the value already in the shipped
  `data.json`.
- `python updater.py --skip-docs` bypasses it entirely.

A change to the documentation can therefore make descriptions go stale. It
cannot stop a permissions update from shipping.

## Fields nothing publishes any more

`arn_format`, `arn_regex`, `docs.api_doc`, `docs.doc_page` and
`docs.context_keys_doc_root` came from service description files AWS no longer
exposes. They are carried forward verbatim from the shipped `data.json` for
services we already know about. New services get an `arn_format`/`arn_regex`
derived from the per-resource ARN formats in the Service Reference API, in the
same style as the values AWS used to provide; the remaining fields stay empty.

The per-resource ARN formats are strictly better data than the single
service-level `arn_format` — consider reading them from the Service Reference
API directly if you need ARN shapes.

## Safety rails

`updater.py` refuses to write a file that fails `sanity_check()`: fewer than
`MIN_SERVICES` services, or more than `MAX_ACTION_LOSS_RATIO` of the currently
shipped actions missing. AWS does retire services, but never in bulk, so a
large drop means a source changed shape rather than a real removal.

Everything printed to stdout becomes the body of the automated pull request;
logs go to stderr.

## Tests

```bash
cd updater && pytest
```

The tests are hermetic — they parse a trimmed HTML fixture and hand-built API
responses, and never reach the network.

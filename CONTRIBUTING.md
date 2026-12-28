# Contributing

Thanks for helping improve Alpaca-py. By participating, you agree to follow our [Code of Conduct](./CODE_OF_CONDUCT.md).

## Choose the right channel

- **Library / SDK issues:** Bugs, feature requests, or questions specific to this SDK → [GitHub Issues](https://github.com/alpacahq/alpaca-py/issues/new/choose).
- **Security vulnerabilities:** Do not report them publicly. Follow the private reporting process in our [Security Policy](./SECURITY.md).
- **Alpaca API bugs:** Bugs in the Alpaca API itself, its OpenAPI specs, or its documentation → [alpacahq/alpaca-api](https://github.com/alpacahq/alpaca-api/issues/new/choose).
- **Community:** API feature requests, general questions, and dashboard bugs → [Alpaca Community Forum](https://forum.alpaca.markets/) or [Slack](https://alpaca.markets/slack).
- **Account help:** Questions about your account, funding, or orders → [Support request](https://alpaca.markets/support/request).
- **Outages:** Service status and incident updates → [Status page](https://status.alpaca.markets/).

Please do not include credentials, account details, request or trace IDs, or other sensitive information in an issue, discussion, pull request, test, or example.

## Contribution policy

### Contributions we welcome

Focused contributions are welcome when they improve this SDK, including:

- bug fixes and compatibility improvements;
- support for documented Alpaca API capabilities;
- focused tests and reliability improvements;
- documentation and examples; and
- maintainability improvements that preserve public behavior.

### Discuss substantial changes first

Open an issue before investing in a substantial SDK design, new dependency, broad refactor, or third-party integration. Early discussion helps confirm that the proposal fits the SDK's scope and avoids duplicated or unusable work.

Bugs in the Alpaca API itself, its OpenAPI specs, or its documentation must be fixed upstream, not patched in this SDK. Report them in [alpacahq/alpaca-api](https://github.com/alpacahq/alpaca-api/issues/new/choose). API feature requests, general questions, and dashboard bugs belong on the [Alpaca Community Forum](https://forum.alpaca.markets/) or [Slack](https://alpaca.markets/slack). Contributions that add support for already documented API capabilities are welcome after the SDK design is agreed with maintainers.

### Out of scope

This repository does not accept:

- trading strategies, algorithm design, or investment advice;
- bugs in the Alpaca API, its OpenAPI specs, or docs.alpaca.markets;
- API feature requests, dashboard bugs, or outage reports;
- questions that aren't about this SDK, including questions about your account, funding, or orders;
- credentials, private account data, request or trace IDs, or other secrets;
- referral links or promotional content; or
- unapproved integrations with third-party products or services.

Contributions that add or promote third-party products or services, including provider-specific clients, API calls, hosted endpoints, referral links, or promotional content, require prior written approval from Alpaca before implementation. Open an issue describing the technical scope; repository maintainers will coordinate the necessary internal review and confirm whether the proposal may proceed. Contributors do not need to identify or contact internal approvers.

Using an ordinary open-source dependency or improving generic interoperability does not by itself make a contribution a provider-specific integration. Maintainers will explain when a proposal falls outside this policy. A pull request that proceeds without the required approval may be closed as out of scope, so open an issue first if you are unsure whether a proposal qualifies.

## License and contribution terms

The project is licensed under the [Apache License 2.0](./LICENSE). Subject to its full terms, the license permits use, reproduction, modification, and distribution of the software. It does not grant permission to use Alpaca trade names, trademarks, service marks, or product names except as described in the license.

Unless you explicitly state otherwise, a contribution intentionally submitted for inclusion in this project is provided under Apache-2.0 without additional terms, as described in Section 5 of the license. This project does not currently require a separate Contributor License Agreement (CLA) or Developer Certificate of Origin (DCO) sign-off.

## Contribution workflow

1. Search existing issues and pull requests.
2. Open an issue first for work described under [Discuss substantial changes first](#discuss-substantial-changes-first).
3. Fork the repository and create a focused branch.
4. Make the change in hand-written source files.
5. Add focused tests for new or changed behavior and update relevant documentation.
6. Run the relevant checks listed below.
7. Open a focused pull request, explain why the change is needed, and respond to review feedback.

Use clear, descriptive commit messages and pull request titles. Conventional Commits are not required, and contributors do not need to squash commits before opening a pull request. Maintainers use GitHub's squash-merge workflow for the final merge.

## Prerequisites

- Python 3.11 or newer, as declared in [`pyproject.toml`](./pyproject.toml).
- [Poetry](https://python-poetry.org/) for dependency and environment management.
- `make` for the repository's documented convenience targets.

## Setup and checks

Install the project and its development dependencies, then install the repository's pre-commit hooks:

```bash
poetry install
poetry run pre-commit install
```

Run the standard checks from the repository root:

```bash
make lint
make test
make generate
```

Format changed SDK and test files with Black before running the lint check:

```bash
poetry run black alpaca/ tests/
```

`make generate` validates the Sphinx HTML build and doctests with warnings treated as errors. It does not generate committed SDK source. There is no numeric coverage threshold, but changed behavior must have focused tests.

When changing documentation, install [Lychee](https://lychee.cli.rs/guides/getting-started/) and run `make check-doc-links` from the repository root. The target rebuilds the HTML and checks links, assets, and anchors in the rendered pages, including shared navigation. SDK documentation URLs resolve to the local build so you can check new pages before they are published. GitHub Actions runs the same check on pushes and pull requests. Use `make check-doc-links LYCHEE_FLAGS=--offline` to check only local targets.

## Testing and financial safety

- Default repository tests and CI must never place live orders or depend on Alpaca credentials. They must be deterministic and use mocks, fakes, or synthetic fixtures for API behavior.
- Opt-in live probes under [`tests/live`](./tests/live) require `--run-live` or `ALPACA_RUN_LIVE=1`. Current probes are read-only and default to Trading paper and Broker sandbox.
- Future mutative live probes must use the `live_mutative` marker, require `--allow-mutative`, and never target Trading live or Broker production.
- Runnable trading examples must use paper trading by default and require an explicit user choice before targeting live trading.
- Real credentials, account identifiers, account data, and production payloads must never appear in tests, fixtures, examples, or committed logs and artifacts. Remove request and trace IDs from public or committed material; share private diagnostics only through Alpaca Support channels when needed.

## Coding Guidelines

### Formatting

This repository uses [Black](https://github.com/psf/black) as its formatter and style enforcer:

```bash
poetry run black alpaca/ tests/
```

Match the surrounding style in files outside Black's configured scope. The repository does not enforce `isort` as a separate check.

### Models

We use [Pydantic](https://docs.pydantic.dev/) for response models and request objects. New response models should extend `alpaca.common.models.ValidateBaseModel` and add Pydantic validation when needed so model instances remain in a consistent state.

New request models, such as `GetNewThingRequest`, should extend `alpaca.common.requests.NonEmptyRequest`. It extends `ValidateBaseModel` and provides `to_request_fields`, which omits `None`, empty dictionaries, and empty strings and converts fields into safe HTTP request values. Non-empty defaults are included even when the caller does not set those fields.

### Request methods

Request methods follow a simple formula. For example, the Trading API method `remove_asset_from_watchlist_by_id` calls `DELETE /v2/watchlists/{watchlist_id}/{symbol}`.

1. Every URL parameter becomes a full method parameter. This example has `watchlist_id` and `symbol`.
2. Non-path request parameters should use a dedicated class that extends `alpaca.common.requests.NonEmptyRequest`. This includes query parameters for GET requests and payload fields for POST, PATCH, PUT, or DELETE requests. The request object centralizes validation and lets future optional fields be added without changing the method signature. If this DELETE endpoint accepted a payload, its final method parameter would use a request type such as `RemoveAssetFromWatchlistRequest`.
3. Use an obvious method name where possible, such as `submit_order` or `get_clock`. For endpoints with multiple URL parameters, especially in the Broker module, use one of these patterns: `{verb}_{noun}_by_{value}`, `{verb}_{noun1}_{preposition}_{noun2}`, or `{verb}_{noun1}_for_{noun2}_by_{value}`.

For the example, use the semantic verb `remove`, identify asset and watchlist as the nouns, then add `by_id` because `watchlist_id` selects the watchlist:

```python
def remove_asset_from_watchlist_by_id(
    self, watchlist_id: Union[UUID, str], symbol: str
) -> Union[Watchlist, RawData]:
```

Apply these conventions to new methods. Existing public names must go through compatibility review and the documented deprecation process before they are renamed.

### Deprecations

Deprecate a method or function with `typing_extensions.deprecated` (PEP 702) rather than a manual `warnings.warn` call. The decorator emits the runtime `DeprecationWarning`, attributed to the caller's line. It also lets tools flag calls before the code runs: Pylance shows them struck through, mypy reports them with `--enable-error-code deprecated`, and pyright reports them when `reportDeprecated` is enabled. Import it under a private name so `from alpaca.<module> import *` doesn't re-export it, and add a `.. deprecated:: <version>` directive to the docstring so the API reference shows it.

```python
from typing_extensions import deprecated as _deprecated

@_deprecated("old_method is deprecated and will be removed in a future version. Please use `new_method` instead")
def old_method(self) -> None:
    """
    .. deprecated:: 0.45.0
        Please use `new_method` instead.
    """
```

`@deprecated` does not apply to enum members. To deprecate one, give the enum `alpaca._deprecating_enum.DeprecatingEnumMeta` as its metaclass and pass a `deprecations={member_name: message}` mapping, as `ActivityType` in `alpaca/trading/enums.py` does. To rename a member, keep the old name as an alias of the new one and deprecate the alias, as `AgreementType` in `alpaca/broker/enums.py` does.

To deprecate a whole enum in favour of a differently named one, decorate the class and pass `stacklevel=2`, as `AssetStatus` in `alpaca/trading/enums.py` does. Without it the warning is attributed to `enum.py`, and Python's default filters hide it. The runtime warning only fires on `OldEnum(value)`; type checkers and IDEs flag member access such as `OldEnum.MEMBER`. Widen request fields and client parameters typed with the old enum to `Union[OldEnum, NewEnum]`, old first so strings keep parsing into the old enum, so code that follows the message still type-checks.

Pass `category=None` instead, so only type checkers and IDEs flag the enum, when a runtime warning would misfire: when the enum also deprecates members through `DeprecatingEnumMeta` (every member would warn), or when a model field falls back to the new enum for values the old one lacks (Pydantic calls the old enum class to look them up, so parsing would warn). `AssetExchange`, `BankAccountType` and `TradeDocumentType` are examples.

An enum that keeps its public name when its generated twin replaces it, such as `OrderStatus` in `alpaca/trading/enums.py`, gives users no other name to migrate to. Deprecate the members the twin lacks at runtime, and mark the enum itself with `category=None` so only type checkers and IDEs flag it. Start the message with `compatibility_shape_message(name)`'s sentence, written out as a literal so type checkers can show it, and then name the members that will go. An enum that keeps members its twin lacks on purpose, such as `OrderSide` with its FIX sides, is not going to switch and is not deprecated.

When a client method returns a deprecated model whose replacement has a different name, first check whether the replacement can stand in for it. It can when every field the replacement declares exists on the deprecated model with a value that old code still handles: the same type, an `int` or `str` enum where the old model had `int` or `str`, or a `str` enum with the same values. Fields only the deprecated model has must already be deprecated individually. Then make the deprecated model a subclass of the replacement, keeping its own field declarations so parsing doesn't change, and keep returning it with no new parameter, as `TradingClient.get_clock` (`Clock` subclasses `LegacyClock`), `TradingClient.get_account` (`TradeAccount` subclasses `Account`) and the account configuration methods (`AccountConfiguration` subclasses `AccountConfigurations`) do. When the Broker client shares the deprecated model but its spec documents the Broker API's own class, return a private subclass of both, as `BrokerClient.get_clock` does with `_BrokerClock` and `BrokerClient.get_trade_configuration_for_account` with `_BrokerTradeAccountConfiguration`, so the result is also the Broker class. Users migrate once, by naming the replacement in their own code; a later release returns the replacement itself and their code keeps working. The model's deprecation message names every replacement and says so, as `Clock` does: "Please use `LegacyClock` instead, or `alpaca.broker.models.LegacyClock` with BrokerClient: every Clock the client returns is already one. The fields are unchanged."

Otherwise, when the replacement changes a field's type in a way old code would notice (such as `float` to `str`, or a renamed field), add a keyword-only `generated: bool = False` that returns the replacement instead, as `TradingClient.get_asset` does. Return the class the route's spec documents (the Broker client returns the Broker API's class). Declare three `typing.overload`s so each call keeps a precise return type:

1. `generated: Literal[False] = False`, returning the deprecated model, decorated with `@_deprecated(..., category=None)`. Type checkers and IDEs then flag every call that still gets the deprecated model, at the call site, without a runtime warning. Write the message as a literal: "Without generated=True, get_asset returns the deprecated Asset. Pass generated=True to get `Assets`, which will become the default in a future version."
2. `generated: Literal[True]`, returning the replacement.
3. `generated: bool`, returning the union of both, so a caller that passes a `bool` variable still type-checks.

Document the parameter as "Defaults to False; a future version will default to True." `generated` has no effect on a client built with `raw_data=True`; say so in its docstring. The model's own deprecation message then names every replacement, including the Broker one, says how to get it, and states what changes in the fields, as `Asset` in `alpaca/trading/models.py` does: "Please use `Assets` instead, or `alpaca.broker.models.Asset` with BrokerClient: pass generated=True to the client methods that return Asset. The replacement has no easy_to_borrow (…), and its min_order_size, min_trade_increment and price_increment are decimal strings, not floats."

`generated=False` is only the default value written out, not a supported way to keep the deprecated model, so the first overload flags it too. Don't add a separate, unflagged `Literal[False]` overload: users who adopted it would have to change their calls again when the default changes.

The flag is a one-step migration for users. A later release changes the default to `True`; calls that pass `generated=True` keep working unchanged, and `generated=False` keeps returning the deprecated model until it is removed. Add a case for each new method, with either pattern, to `tests/type_checks/generated_overloads.py`.

Models and requests follow the same split. A class replaced by a differently named one, such as `MarketOrderRequest` (replaced by `CreateOrderRequest`), gets a literal `@_deprecated(message, category=None)` and `@_warn_on_direct_instantiation(message)` with the same message: users see a runtime warning that tells them what to switch to when they instantiate it, and clients stay silent when they build it from an API response. A class that keeps its public name when its generated twin replaces it (a compatibility shape, such as `Order` in `alpaca/trading/models.py`) gets only the literal `@_deprecated(message, category=None)`, with the shape sentence as its message. There is nothing to migrate to yet, so a runtime warning would only break callers that run with warnings as errors, for example test suites that build fake `Order` objects.

To deprecate a model field, use Pydantic's `Field(deprecated="...")` and keep the field's existing type and default. Pydantic warns when the field is read and stays silent during parsing and serialization, as `Asset.easy_to_borrow` in `alpaca/trading/models.py` does.

### OpenAPI code generation

Enums, response models and request classes are generated from the OpenAPI specifications pinned under
`tools/openapi/specs/`. Do not edit the generated modules by hand. Change the specification, the repository-owned
templates in `tools/openapi/templates/`, or the per-API settings in `tools/openapi/surfaces/<name>/`
(`manifest.json`, `sdk.json`, `patches.json`) and regenerate.

**Prerequisites:** Poetry, Node.js with `npm`, and a Java runtime. `@openapitools/openapi-generator-cli` is pinned in
`package.json` and downloads the generator JAR on first run, so the first generation needs network access.

```shell
# Optional: refresh the pinned specifications from the official sources
make fetch-openapi

# Regenerate the SDK code (installs the npm and poetry toolchains first)
make generate-openapi
```

Generation classifies new schemas that only requests or only responses reach in `manifest.json`, prunes schemas the
specification dropped, and adds new names to the public re-export blocks, then reports each change for review. It fails
when a schema is reached by both sides or by no operation, or when a public module re-exports a dropped name; classify
the schema in `manifest.json` (or list it in `manualSchemas`) and run it again.

**Drift check:** CI-style verification never edits files. It reports generated artifacts that no longer match the pinned
specifications:

```shell
make check-openapi
```

Run it before opening a PR, and commit the regenerated files together with the specification or surface change that
caused them.

## Checking backward compatibility

Before merging changes that touch the public SDK surface, compare this branch against a
published `alpaca-py` release:

```shell
# Latest version on PyPI (quiet: breakings + summary only)
make check-api-breakage

# Explicit baseline (recommended when reviewing a known release)
make check-api-breakage AGAINST=0.43.5

# Full progress + AexPy view + additive enum/model lists
make check-api-breakage VERBOSE=1

# Keep AexPy / contract JSON artifacts for inspection
make check-api-breakage AGAINST=0.43.5 WORKDIR=/tmp/aexpy-alpaca

# Baseline against a fetched remote ref (e.g. origin/master) instead of a release
make check-api-breakage BASELINE_REF=origin/master WORKDIR=/tmp/aexpy-alpaca
```

The target runs `tools/scripts/compare_api_breakage.py`, which:

1. Builds a wheel from the current tree and obtains the baseline wheel, downloaded
   from PyPI (`--against`), or built from a git ref in a throwaway worktree and cached
   under the workdir by commit SHA (`--baseline-ref`)
2. Runs [AexPy](https://github.com/StardustDL/aexpy) for API-level removals and
   signature changes. AexPy ranks a new optional parameter on a method as breaking
   because a subclass override with the old signature would reject it; callers are
   unaffected, so the script counts those as compatible and lists them under
   `VERBOSE=1`. Findings for a module-private name (`_helper`) are ignored;
   `__init__` and other dunder methods still count
3. Snapshots public enum membership (`name -> value`), base classes, and public
   Pydantic model field contracts (type, requiredness, aliases), then reports
   removals and value/contract changes as breaking. A class whose defining module
   changed is not a break when its old import path still resolves to it and its
   base classes are unchanged; field annotations are compared after that rename.
   A field type that only gains union members is compatible and listed under
   `VERBOSE=1`. A field using `union_mode="left_to_right"` stays order-sensitive,
   so a change there is still breaking.
4. Compares public callable return annotations when AexPy left the resolved return
   type empty. A resolved change AexPy ranked compatible is checked again only for
   `dict` / `Mapping` / `MutableMapping` keys and for a dropped `RawData` or
   `List[RawData]` member: AexPy treats every generic argument as covariant, so
   `Mapping[Base, V]` -> `Mapping[Sub, V]` would otherwise pass even though
   `result[base_key]` no longer type-checks. Equivalent spellings
   (`List` / `list`, reordered unions, `Optional[X]` / `X | None`) are ignored.
   A narrower return, such as dropping `| None` or returning a subclass
   (`Account` -> `AccountExtended`, also inside `List[...]`), does not fail the
   check. Neither does a `None` return that gains a value: type checkers reject
   using a `None` result, so callers could only discard it.
   These compatible changes are listed under `VERBOSE=1`. Dropping `RawData`
   (`dict[str, Any]`) or `List[RawData]` (`list[dict[str, Any]]`) is breaking, also
   inside a generic such as `Iterator[...]` and when AexPy ranked the change
   compatible, because that means `raw_data=True` stopped being honored. Any other
   change to an existing annotation is breaking.
5. Reads `@overload` stubs from the snapshot, including parameter types. They are
   erased at runtime, so the steps above only see the implementation's return
   annotation, and the same is true of AexPy's `ChangeReturnType` findings. Stubs are
   walked in declaration order. A stub that no baseline-shaped call can select is
   skipped: it adds a required parameter, it is incompatible with the old signature,
   or a parameter that must be supplied has a builtin type that cannot overlap the
   baseline type. A parameter both signatures let callers omit does not skip the stub.
   A stub that only some baseline calls select — a narrower parameter type, or a
   parameter that used to be optional — contributes its return and the walk continues.
   The walk stops at the first stub that accepts every baseline input. The change is
   not reported when the union of the returns collected equals the baseline return,
   spelling and union order aside. This is how a new opt-in argument such as
   `handle_pagination` can widen the implementation's return without changing what
   existing callers are told. Anything else stays reported. The same rule filters
   AexPy's return findings, and the adjusted entries drive the summary, the report,
   and the exit status. These are listed under `VERBOSE=1`. Known limitations:
   the baseline is judged by its implementation signature, not by any `@overload`
   stubs it already had, changes made only to stubs are not detected, and parameters
   are matched by name rather than position.

The Makefile target is quiet by default. Useful flags on the script itself:

| Flag | Effect |
| --- | --- |
| `--against VERSION` | Baseline PyPI version (default: latest) |
| `--baseline-ref GITREF` | Baseline a git ref (e.g. `origin/master`) instead of a release; mutually exclusive with `--against` |
| `--workdir DIR` | Persist wheels and JSON reports (and cache the `--baseline-ref` wheel) |
| `--verbose` | Progress, full AexPy view, additive enum/model changes (Makefile: `VERBOSE=1`) |
| `--fail-on-breaking` | Exit `1` when breakings are reported (Makefile always passes this) |
| `--fail-on-unknown` | Also fail on AexPy "unknown" ranks (mostly alias retargets) |
| `--skip-contracts` | Skip enum/model contract snapshots; AexPy only |

AexPy alone can report noisy `Change alias` findings when a type moves between modules
while remaining importable from the same public path. Treat the enum and model contract
section as the practical backward-compatibility gate for those migrations.

#### Iterating against a git ref

`--baseline-ref` (Makefile `BASELINE_REF=`) builds the baseline wheel from a git ref
in a detached worktree, so you can diff against unreleased code. Pair it with a
persistent `WORKDIR`: the baseline wheel is cached by the ref's commit SHA and reused
across reruns, so only the current-tree wheel rebuilds each iteration (and the cache
refreshes automatically when the ref advances to a new commit).

Fetch first (`git fetch origin`) and baseline the remote-tracking ref. A stale local
`master` makes `git merge-base` land on the old tip, so upstream API changes in
between are reported as this branch's breakages. Fork contributors should fetch
`upstream` and use `upstream/master` in place of `origin/master`.

```shell
# Everything on your branch vs the fetched default branch
make check-api-breakage BASELINE_REF=origin/master WORKDIR=/tmp/aexpy-alpaca

# Only what the branch adds on top of the fetched default branch: baseline the
# merge-base so shared history is excluded and you see just this branch's new breakages
make check-api-breakage BASELINE_REF=$(git merge-base origin/master HEAD) WORKDIR=/tmp/aexpy-alpaca
```

### Consumer checks

`consumer_checks/` holds SDK code written the way users write it, frozen against
the last release (`consumer_checks/BASELINE`) and replayed offline on every PR.
`make check-api-breakage` compares signatures; consumer checks compare what the
SDK sends and returns. Details are in [consumer_checks/README.md](consumer_checks/README.md).

What a change needs:

- **New public API** (a client, a method, a method parameter, a request field or
  a response field): add or extend a scenario under `consumer_checks/scenarios/`
  that uses it, and record it with `make consumer-record` (keys: `.env.example`).
  If the API is not in the BASELINE release yet, set
  `since="<first release with it>"` on the scenario: it is then recorded with
  your branch's SDK. CI fails when a public method has no recorded scenario
  (`coverage_allowlist.txt`), and when anything new since BASELINE is not
  exercised: a parameter nobody passes, a request field nobody sets, a response
  field nobody sees with a value (`surface_allowlist.txt`). Run
  `make consumer-surface` to see what is missing.
- **A change users will see**: replay fails. Fix the SDK, or, if the change is
  intended, update the recording (`make consumer-record ARGS="--consumer-rerecord
  -k <scenario>"`), add the `sdk-breaking` label, and describe the impact and the
  migration in the PR and the release notes.
- **A pandas, numpy or pydantic bump in `poetry.lock`**: run `poetry install`
  and `make consumer-refresh`, which re-takes the snapshots offline.

Replay checks a PR against stored responses. If the PR changes how the SDK
talks to the API (the HTTP layer, auth, retries, request serialization), also
add the `consumer-live` label: it runs the scenarios against the real paper API
with your branch's code, on each push while the label stays.

Run `make consumer-check` before opening a PR. That type-checks the scenarios,
replays them, and fails if a public client method has no recorded scenario
(`consumer_checks/check_coverage.py --strict`). After each release, a workflow
moves BASELINE to it and opens a PR with the re-recorded scenarios.

## Pull request checklist

Before requesting review, confirm that:

- the change is focused and follows the contribution policy;
- any substantial API, dependency, or third-party work was discussed with maintainers before implementation;
- `make check-api-breakage` was run when the change could affect the public SDK surface;
- `make consumer-check` passes, new public API (a method, a parameter, a request or response field) is exercised by a recorded consumer scenario, and unreleased API sets `since=` (see [Consumer checks](#consumer-checks));
- if a consumer recording changed, the PR has the `sdk-breaking` label and its description says what changes for users and how to migrate;
- new or changed behavior has focused tests when applicable;
- default tests are deterministic and credential-free and cannot place live orders, trading examples default to paper trading, and fixtures use synthetic data;
- documentation and examples are updated when applicable;
- applicable formatting, test, and documentation checks pass;
- no credentials, account data, request or trace IDs, or other secrets are included; and
- any provider-specific integration or promotional contribution has written Alpaca approval confirmed by repository maintainers.

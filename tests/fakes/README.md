# Test Fakes & `FakeBrowserAdapter` Scenario Format

Every Protocol in `jarvis.contracts` has a corresponding fake in `tests/fakes/` so all layers can be tested without real network, audio, or browser I/O.

## `FakeBrowserAdapter` Scenario Format
`FakeBrowserAdapter` is a state machine over `dict[str, FakeBrowserState]`:

- `url`: Current page URL for that state.
- `snapshot_text`: Compact accessibility tree text (from scrubbed `tests/fixtures/snapshots/`).
- `refs`: `dict[str, RefInfo]` mapping ref IDs (`e1`, `e2`, ...) to `role`, `name`, `value`, `states`.
- `on`: `dict[tuple[action, key], str | ErrorCode]` transition table:
  - `action` is `"click"`, `"fill"`, `"type_text"`, or `"press"`.
  - `key` is the resolved element's `name` (or ref), or key name for `"press"`.
  - Value is either the next state name (`str`) or an `ErrorCode` (`STALE_REF`, `ACTION_BLOCKED`, `TIMEOUT`, `ELEMENT_NOT_FOUND`) to inject.
- `actions`: Recorded list of `(action_name, args_dict)` for test assertions.

# Construction Core

## Document every change

- Read `DOCUMENTATION.md` before changing this app. Keep its file map, behavior descriptions,
  and rollout notes accurate in the same change, including additions, moves, and deletions.
- Add one entry per completed logical change to the change history in `DOCUMENTATION.md`,
  including code, configuration, tests, assets, translations, and documentation-only changes.
  Group related file edits in one entry; do not log every keystroke or create recursive entries
  for the history update itself. Preserve existing entries.
- Each entry must record the actual date, affected files, what changed and why, observable
  behavior, checks actually run and their results, and any rollout steps or known limits.
  State explicitly when a check was skipped or a change has no runtime effect.
- Update `README.md` when user instructions, supported behavior, or installation steps change.
  Never record credentials, private business data, or unverified test/deployment claims.

## Comment changed code where the reason matters

- Review comments around every changed behavior. Add or update concise comments explaining
  non-obvious business rules, accounting decisions, permission checks, compatibility workarounds,
  ordering constraints, and side effects that the code alone does not explain.
- Give new or substantially changed non-trivial functions a short docstring or equivalent
  explanation of their purpose and relevant inputs, outputs, or side effects when unclear.
  Reuse an accurate existing explanation; avoid comments that merely repeat the code.
- Remove or correct stale comments in the code you touch. Keep generated type-annotation blocks
  intact. For formats without comments, such as JSON, document the reason in `DOCUMENTATION.md`.
- Mark an intentional shortcut with a known limit as
  `shortcut: <the limit>, <when to upgrade>`.
- Before finishing, review the diff for documentation and comment accuracy, run the required
  checks below and checks relevant to the changed behavior, and record the results in the history.

## Keep all three languages current

Every change to user-facing text must update English (`en`), Italian (`it`), and Arabic (`ar`)
in `construction_core/translations/{en,it,ar}.csv` in the same change. This includes navigation,
metadata labels, dashboards, reports, dialogs, help text, empty/loading states, and validation messages.
Do this automatically as part of the task; do not defer translations or ask the user to remind you.

- Keep source messages in English. Preserve the existing English unit-label overrides.
- Use `__("literal")` in JavaScript and `_("literal")` in Python at the display boundary.
  Mark labels stored in metadata with Frappe's `N_("literal")`, which keeps the stored English value.
- Mark literal labels where they are defined in arrays/maps; a later `__(variable)` alone is
  insufficient for extraction. JSON labels are extracted by the translation coverage test.
- Never translate field names, DocType names used as identifiers, routes, API arguments, filter
  values, currency codes, or user-entered business data. Translate their displayed labels only.
- Preserve placeholders (`{0}`, `{1}`), HTML tags, escaping, punctuation intent, and meaningful
  accounting terminology. Use natural Italian and clear Modern Standard Arabic.
- Keep UTF-8 CSV files sorted by English source, with exactly two columns, no header, no duplicate
  keys, and no empty translations. All three files must have the same source keys.
- Add, revise, or remove message rows with the corresponding source change; retain shared unit aliases.
- Before finishing, run from the bench root:
  `env/bin/python -m unittest construction_core.tests.test_translations`
  and relevant tests for the changed behavior. Fix missing translations and placeholder failures.
- For a local rollout, clear the intended site's cache after translation changes. Do not change
  users' saved language preferences or run a migration just to load translation files.

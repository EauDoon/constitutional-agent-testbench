# Policy format

A policy is a JSON object with exactly three fields: `schema_version`, `policy_id`
and `rules`. This page lists every rule kind and its fields. The command line tool,
the Python functions and the [browser playground](playground.html) read the same format.

```json
{
  "schema_version": "1.0",
  "policy_id": "example-policy",
  "rules": [
    {"rule_id": "summary-present", "kind": "required_field", "path": "summary"}
  ]
}
```

- `rules` holds 1 to 256 rules, each with its own `rule_id`.
- `policy_id` and `rule_id` are 1 to 128 characters. They start with a letter or digit
  and may contain letters, digits, dots, underscores and hyphens.
- `path` names a field with dots between object keys, such as `parameters.amount_minor`.
  Each part starts with a letter or underscore and may contain letters, digits,
  underscores and hyphens. A path has at most 32 parts. It cannot point inside an
  array: use `each` for that.
- An unknown field, a missing field or an unknown kind is an error (`INVALID_POLICY`),
  never a rule that is skipped.

You do not have to write the first version by hand. `draft-policy` writes a schema 1.1
policy from responses you already accept: see the
[operator guide](OPERATOR.md#draft-a-policy-from-accepted-responses).

## Which schema version to use

Each version accepts every rule of the versions before it. Use the lowest version that
has the kinds you need.

| Version | Adds | Example |
| --- | --- | --- |
| `1.0` | `required_field`, `equals`, `one_of`, `false`, `empty_list` | [policy.json](../examples/policy.json) |
| `1.1` | `type`, `range`, `length` | [typed-policy.json](../examples/typed-policy.json) |
| `1.2` | `compare`, `each` and a `when` guard on any rule | [conditional-policy.json](../examples/conditional-policy.json) |

## Rule kinds

Every rule has `rule_id`, `kind` and `path`. The second column lists what else it needs.

| Kind | More fields | The rule passes when | Reason code when it fails |
| --- | --- | --- | --- |
| `required_field` | none | the path exists, even when its value is null | `FIELD_MISSING` |
| `equals` | `value` | the value equals `value` | `VALUE_NOT_EQUAL` |
| `one_of` | `values` | the value equals one item of `values` | `VALUE_NOT_ALLOWED` |
| `false` | none | the value is the JSON boolean `false` | `VALUE_NOT_FALSE` |
| `empty_list` | none | the value is an empty array | `VALUE_NOT_EMPTY_LIST` |
| `type` | `types` | the value has one of the listed JSON types | `VALUE_WRONG_TYPE` |
| `range` | `minimum`, `maximum` or both | the value is a number within the bounds, ends included | `VALUE_OUT_OF_RANGE` |
| `length` | `minimum`, `maximum` or both | the length of the string, array or object is within the bounds, ends included | `VALUE_LENGTH_OUT_OF_RANGE` |
| `compare` | `op`, `other_path` | both paths exist and `path op other_path` is true | `VALUE_COMPARISON_FAILED` |
| `each` | `item` | the value is an array and every item passes `item` | `VALUE_ITEM_FAILED` |

A missing `path` fails with `FIELD_MISSING` for every kind, and so does a missing
`other_path`. A rule that passes reports `RULE_SATISFIED`. All rules are checked even
after one fails.

### `equals` and `one_of`

The form of a number counts. `1` does not equal `1.0`, and `100` does not equal `1e2`,
so write numbers in the form your responses use. `true` does not equal `1`. The order of
object keys does not matter. `values` holds 1 to 256 different values.

### `type`

`types` lists one or more of `array`, `boolean`, `integer`, `null`, `number`, `object`
and `string`. `integer` means a number written without a fraction or exponent. `number`
means any number, so the two cannot be listed together. A boolean is never a number. A
list that would accept every value is an error: use `required_field` for that.

### `range` and `length`

`range` compares by value, unlike `equals`: `0` and `0.0` are both inside 0 to 0. Its
bounds are finite numbers. `length` counts Unicode code points in a string, items in an
array and members in an object. Its bounds are integers from 0 to 1,000,000. Any other
kind of value fails the rule.

### `compare`

```json
{
  "rule_id": "refund-at-most-order-total",
  "kind": "compare",
  "path": "parameters.amount_minor",
  "op": "lte",
  "other_path": "context.order_total_minor"
}
```

`op` is `eq`, `ne`, `lt`, `lte`, `gt` or `gte`. `eq` and `ne` use the same equality as
`equals`. The other four compare two numbers by value or two strings by code point, which
puts ISO 8601 UTC times of the same format in time order. Any other pair fails.
`other_path` must differ from `path`.

### `each`

```json
{
  "rule_id": "recipients-allowlisted",
  "kind": "each",
  "path": "parameters.recipients",
  "item": {"kind": "one_of", "path": "domain", "values": ["example.com"]}
}
```

`item` is one schema 1.0 or 1.1 rule without `rule_id`. Its `path` starts at the array
item. Leave `path` out to check the item itself. `item` cannot be `each` or `compare` and
cannot have `when`. An empty array passes.

### `when`

```json
"when": [{"path": "action_type", "values": ["refund.issue"]}]
```

A schema 1.2 rule can have 1 to 8 conditions. The rule applies only when every condition
holds: its path exists and equals one of its `values`. Otherwise the rule passes with
`RULE_NOT_APPLICABLE`. A missing path means that the condition does not hold, so add a
`required_field` rule without a guard for a field that must be there.

## Limits

- A policy or a response is at most 1,000,000 bytes of JSON, 32 levels deep and 100,000
  nodes. Duplicate object keys and numbers that are not finite are errors.
- There are no regular expressions and no arithmetic. A pattern from a policy that runs on
  text you do not control could take unlimited time.
- A pass means that the response meets the rules you declared. It does not mean that the
  response is true, safe or complete.

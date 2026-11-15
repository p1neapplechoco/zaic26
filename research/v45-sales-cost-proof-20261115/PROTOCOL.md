# Experimental proof of missing recorded sales-line cost

This source-only experiment addresses an independently diagnosed failure to
certify a required input as absent. It changes a fresh derived copy of original
V45 source58 only. The running PUBLIC1000 experiment, selected release, model,
examples and prepared inputs remain frozen. No receiving public cases or answer
references enter development, tests or request matching. No model calls occur.

The new fact is `sales_line_cost`: a narrowly bound, affirmative aggregate
gross-profit request requires cost recorded on sales lines under the original
approved rulebook. The original rulebook's gross-profit rule requires recorded
sale-unit cost and forbids reconstructing it from receipts or lots. Existing
rule approval APIs must authorize that dependency; missing or changed rulebook
approval gives `unknown`. Revenue, net profit, generic profit, stock valuation,
quoted names, commentary and negated requests do not establish this new fact.
This first version may reject unsupported wording rather than widen the claim.

`verify_source_fact(..., rulebook_text=None, source_dir=None)` retains the existing API and
certificate shape. Its new fact dispatch uses the existing complete raw
inventory and literal-identity masking. Existing fact behavior stays unchanged.
Derived pipeline calls forward the actual rulebook and business source directory; the FACTS-driven decoder,
typed unanswerable path and source preflight discover the new fact normally.
The helper API is `sales_cost_request(question, masked_question=None)` and
`verify_sales_cost(cert, *, meta, readme_text, columns, nonblank, contracts,
note_domains, profile, rulebook_text, db_path, source_dir)`. It has no model, question-ID or business
rules. The builder verifies frozen58/configuration bytes and records exact
derived source differences; generated source and databases are not Git assets.

Only `absent` authorizes an unanswerable result. It requires all of the following:

- A single original-question gross-profit request bound independently of any
  model plan, under the approved original rulebook dependency.
- Existing README fingerprint, declared source identities, tabular-source,
  exact database-table inventory, readable raw columns and row-count checks.
- Independent raw-directory coverage is mandatory for this new fact. Exact file
  names, sizes and SHA256 bytes must match the raw-cache fingerprint. A separate
  CSV/openpyxl reader enumerates actual headers, all XLSX sheets including hidden
  sheets, and nonblank row counts against cache `_source`/`_sheet` origins. Any
  omitted file, sheet, named header or row, unreadable encoding, ambiguous header
  layout, unbound origin or unsupported format gives `unknown`. This first
  version supports CSV/XLSX only; absence of `source_dir` is `unknown`. Existing
  facts keep their prior behavior. This closes producer omission as a route to
  absence while retaining the recorded-source scope of the claim.
- Nonblank content preceding the independently matched worksheet header and
  formula cells are not silently discarded or evaluated: both give `unknown`.
  A later separately proved export-metadata adapter would be needed to certify
  such layouts. Unclassified retained headers also stay unknown when blank.
  Invalid typed raw columns remain unknown even when their header is documented;
  a second differently shaped table embedded after the main header is not
  silently treated as valid sales rows.
- XLSX acceptance is restricted to a closed plain-cell package. Unknown ZIP
  parts, comments/threaded comments, drawings, embeddings, external relationships,
  defined names, sheet non-cell features such as footers/hyperlinks, free-text
  document properties and custom number formats give `unknown`. The certificate
  never evaluates formulas, follows external content or applies OCR. Ordinary
  formatting metadata does not supply business facts.
- Cost-bearing README content outside consumed formal column contracts and file
  identities remains unknown. The proof does not parse prose cost statements,
  ignore their values, or convert them into sale-unit costs. Formal purchase,
  lot and catalogue cost columns retain their separate disposition checks.
- Cost-bearing textual cell values or allowed formatting/document metadata are
  also unknown, even inside an otherwise recognized string column. This is a
  refusal to interpret inline Cost/COGS hints, not a cost-value extractor. Numeric
  values in independently scoped purchase/lot cost columns remain separate.
  Literal entity names may conservatively make the proof unknown.
- Cost-bearing sale-related file/source/sheet identities also remain unknown
  unless their scope is independently proven to be non-sale. Consuming a formal
  file-list identity masks only the filename, never any trailing prose. XML
  metadata tail text is subject to the same unconsumed-cost-content guard.
  Worksheet cell trees and shared strings must have a closed plain structure;
  unknown descendants, rich-text payloads or unconsumed text are unknown. Cost
  hints in shared-string entries are unknown even if no parsed cell uses them.
- At least one positively identified sale-line source. Every unioned source
  identity and resolvable worksheet description participates in role checks.
  Missing/conflicting identity or worksheet scope, ambiguous roles, source or
  metadata errors, and unclassified populated text give `unknown`.
- No retained sales-cost candidate header or formally documented cost field in
  any sale-related source, including alternate sale/item-keyed cost tables.
  Presence is checked before values. Zero is recorded cost; all-null/allblank,
  invalid or partially missing cost columns never establish absence.
- Other sources have a positive, nonconflicting source/role disposition.
  Purchase, lot and catalogue costs are neither sales-line costs nor permission
  to synthesize them. Their existence alone proves nothing about missing sales
  cost. An unidentified side source remains `unknown`.

Profile measure absence, canonical null costs and executor errors are never
absence evidence. Nonempty known cost fields produce `present` when their raw
numeric role is sound; ambiguous or missing values produce `unknown`. The
certificate describes missing recorded sales-line cost in this complete source
universe, never missing physical costs or a numeric gross-profit value.

Fictional test matrix, fixed before implementation:

- Complete documented sales without cost: absent, including multiple sources.
- Profile omission alone, missing database/source, stale README, mismatched
  tables/rows, source errors or unresolved metadata: unknown.
- A silently omitted unlisted/hidden raw worksheet or retained header despite a
  self-consistent cache/metadata inventory: unknown under independent coverage.
- A prefixed sale-cost mini-table or formula header hidden by the producer's
  promotion/cached-value behavior: unknown under independent coverage.
- Costs recorded in workbook comments, defined names, footers or external
  hyperlinks: unknown under the plain-cell package guard.
- Explicit unstructured README cost statements: unknown; source fingerprints
  alone cannot justify ignoring a cost-bearing prose channel.
- Inline unit-cost/COGS text inside item/customer strings: unknown; no values are
  extracted or inferred from the string.
- Cost zero, nonzero, all-null, blank, malformed and partially populated: never
  absent; retained underscore and duplicate-header variants remain visible.
- Cost on a differently named/unioned/later source or sale-keyed side table:
  never absent; foreign descriptions and conflicting sheet scopes cannot hide it.
- Purchase/lot/catalogue cost only: cannot replace sale cost; absence additionally
  requires complete closed sale-source proof and positive other-source scope.
- Unclassified populated text or mixed-content descriptions: unknown.
- Revenue/net-profit/stock-value, negation, quotation and incidental mentions:
  unbound; multiple periods do not authorize a period-specific absence claim.
- Actual derived typed decoder/source preflight returns certified unanswerable
  on a fictional source without contacting a planner; existing fact regressions
  retain their original behavior.

Validation is CPU-only using the project's pinned Python. Root separately owns
any later native CPU certification, protocol or inference experiment. The
diagnosed receiving case is excluded from examples and fictional fixtures.

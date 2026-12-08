# Include routing scope and Sphinx evidence

Audited experimental tree at `15f1af327`; production was not opened or changed.
The reviewer archive contains the file-and-line inventory, executable probe
and raw Sphinx output. Inventory counts are textual matches, not parsed edges.

## Manual conventions

- 274 ordinary RST and 16 fragment include directives.
- 236 `:start-after:`, 34 `:end-before:`, and 38 `:start-line:` lines
  (all 38 use value 1). No matching `:end-line:` or literal/code include
  option lines were found in the tracked RST tree.
- `manual/video_editing/edit/montage/modifiers/creative/sepia.rst:8` uses
  two marker-clipped includes of the same compositor source, then a relative
  masking fragment. The same probe verified relative `:start-line: 1` includes
  in `manual/troubleshooting/gpu/windows/other.rst:6`.
- `manual/conf.py:158` contains only a commented exclusion example;
  `source_suffix` is `.rst` at line 238. GPU `_common` sources are orphans,
  not exclusions; Sphinx found them as standalone documents. This does not
  establish the document set of every production builder.
- Three `only` directives were found, all in `manual/index.rst`. The Manual
  registers `reference` and `peertube`; the audit did not establish a real
  include inside their directive bodies. No nested clipped path was verified.

## What the probe establishes

| Issue | Classification | Evidence |
| --- | --- | --- |
| Direct and nested ordinary include translations | Resolved in checkpoint | Prior Vietnamese HTML regressions passed; no compiler edits in this audit. |
| Marker-clipped Sepia body | Conservative over-invalidation on actual Manual sources | The compositor's “Standard color input image.” is absent from the video editor POT and HTML, yet its compiler route contains the video editor domain. This does not establish a missing translation. |
| Excluded ordinary include source | Confirmed synthetic routing defect | `shared` is absent from `env.found_docs` but remains a compiler domain; both including pages list the excluded file as a dependency. |
| Using PO locations as absolute clipping offsets | Confirmed unsafe | Two different slices produced different messages with the same source filename and line 1 in parsed nodes and POT locations. |
| Repeated reference resolution | Performance inefficiency | Previously profiled; no reuse or fresh benchmark in this audit. |
| Custom directives, negative offsets and nested clipped ranges | Unsupported or unverified | Do not infer a production omission from the inventory. |

## Authority and invalidation

`env.found_docs` expresses Sphinx discovery for the configuration used to
create that environment, not its freshness. `env.dependencies` supplies
file-level invalidation, not message membership: both synthetic pages depend
on the same file despite including different messages. Extracted messages
from parsed doctrees and per-domain POTs distinguish the two slices; retain
the domain association before flattening. The probe does not establish
equivalence for every builder, condition, context, or plural.

Next, validate a parser-derived membership handoff on a clean build and an
incremental build, including excluded-document removal and a newly effective
translation. Treat parser/configuration identity, source generations, and
effective PO/reference membership as distinct inputs. Only reuse compiler
indexes when that evidence is current; preserve the conservative fallback
for missing or inconsistent evidence. Do not reuse a stale environment or
compare PO line numbers directly to include options.

Deployment remains on hold. Runtime fixes, fresh benchmark, production-scale
clean comparison, migration/restart checks, isolated live GUI checks, and
independent replay are not completed by this audit.

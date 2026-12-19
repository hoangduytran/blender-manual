# Enclosure correction: semantic difference report (CP8, 2026-12-19)

Change: `build_files/extensions/repeatable_extract.py::_is_inside_outer_group` (uncommitted, working tree).
Inputs: the Reduced Manual (`blender-manual-test`, tests/manual + tests/locale, read only), copied twice to
`$S/cp8/enclosure/rm/{old,new}` with HEAD f0e0a85e7 `build_files/` + `tools/` (git archive). The two copies
differ only in `repeatable_extract.py` (old = HEAD, new = the correction). Each copy was built
in full with the existing launcher (`tools/launcher.py build --build-root build/tests --langs en,vi,fr --local`),
with both runs returning rc=0. Authoritative stored state: MIHR environment commits vi `d7a7f65b` / fr `0b4fc6e4` (generation 12,
`BLENDER-REDUCED-MANUAL-EVIDENCE/english/run45-pkz-retired/private/.../mihr.git`, read with `git show` only).

**Where the defect acts.** Extraction (`extract_repeatable_records`) never calls hint classification: a REPEAT
record is `(source, line, tag, msgid, msgstr, page, section, glossary, ordinal)` taken from the doctree. The
enclosure function feeds `classify_terminal_hint`, which decides the reading-hint **marker** written into the
HTML (`reading_hint_metadata.mark_document` / navigation) and the near-miss QA report
(`repeatable_mismatch.txt`). So the correction modifies no REPEAT JSON record and no repeatable.po entry. What it
changes is the reading-hint decision of some records and some short paragraphs.

## Affected REPEAT occurrences (records whose hint decision changes)

### 1

- **Language / document / source / occurrence id:** vi, `addons/rigify/rig_features`,
  `manual/addons/rigify/rig_features.rst:333`, tag `term`, id `f5ba71fbb27adb33` (vi ordinal 51).
- **English:** `IK Start (Extra) :guilabel:`Optional``
- **Translated:** `Đầu IK (Bổ Sung) [IK Start (Extra)] Tùy Chọn (Optional)`
- **Doctree (authoritative):** term children = Text `Đầu IK (Bổ Sung) [IK Start (Extra)] ` + inline.guilabel
  `Tùy Chọn (Optional)`. `(Bổ Sung)`, `[IK Start (Extra)]` and `(Optional)` are independent groups; the last
  is even a separate node. The old code treated the `(` of `(Bổ Sung)` and the `)` of `(Optional)` as a pair
  enclosing `[IK Start (Extra)]`: **defect confirmed**.
- **Previous REPEAT JSON record** (stored commit d7a7f65b; byte-identical to the fresh old build):
  English row `["f5ba71fbb27adb33","manual/addons/rigify/rig_features.rst",333,"term","IK Start (Extra) :guilabel:`Optional`","addons/rigify/rig_features.html","spline-tentacle",false]`;
  translation `msgstr["f5ba71fbb27adb33"] = "Đầu IK (Bổ Sung) [IK Start (Extra)] Tùy Chọn (Optional)"`, `ordinal = 51`.
- **Corrected REPEAT JSON record:** identical, byte for byte (unchanged).
- **Reason:** no addition, removal or modification of the record. Only the hint decision changes. It was
  `(Optional)`, source `Optional`, offset 45. It is now `[IK Start (Extra)]`, source `IK Start (Extra)`,
  offset 17, side english, exact. The bracketed group is no longer falsely enclosed. Under the unchanged rule
  "first exact group in text order wins", it now comes before `(Optional)`.
- **repeatable.po:** no difference (entry `IK Start (Extra) :guilabel:`Optional`` unchanged).

### 2

- **Language / document / source / occurrence id:** vi, `addons/rigify/rig_features`,
  `manual/addons/rigify/rig_features.rst:340`, tag `term`, id `53815fd3dc9ccdec` (vi ordinal 53).
- **English:** `IK End (Extra) :guilabel:`Optional``
- **Translated:** `Đuôi IK (Bổ Sung) [IK End (Extra)] Tùy Chọn (Optional)`
- **Doctree:** same structure as #1 (Text + inline.guilabel). Defect confirmed.
- **Previous REPEAT JSON record:** English row `["53815fd3dc9ccdec","manual/addons/rigify/rig_features.rst",340,"term","IK End (Extra) :guilabel:`Optional`","addons/rigify/rig_features.html","spline-tentacle",false]`;
  `msgstr = "Đuôi IK (Bổ Sung) [IK End (Extra)] Tùy Chọn (Optional)"`, `ordinal = 53`.
- **Corrected REPEAT JSON record:** identical (unchanged).
- **Reason:** as #1. The hint moves from `(Optional)` (offset 44) to `[IK End (Extra)]` (offset 18).
- **repeatable.po:** no difference.

fr: 0 records with a changed hint decision.

## Reading-hint changes outside REPEAT records (short paragraphs; HTML only)

`mark_document` also marks short translated paragraphs that are not REPEAT records. These changed (vi; fr none):

| Document, source:line | English (msgid) | Old marker | New marker |
|---|---|---|---|
| addons/node_wrangler, node_wrangler.rst:529 | `:menuselection:`Add --> Input` for :guilabel:`Compositor`, or :menuselection:`Add --> Texture` for :guilabel:`Shader`` | `(Shader)` | `(Input)` |
| addons/node_wrangler, node_wrangler.rst:544 | `…Add --> Input Add Image Sequence… for :guilabel:`Shader`` | `(Shader)` | `(Input Add Image Sequence)` |
| addons/rigify/metarigs, metarigs.rst:55 | `:menuselection:`Add --> Armature --> Single Bone`` | `(Single Bone)` | `(Armature)` |
| addons/scene_gltf2, scene_gltf2.rst:196 | `…from Menu: Add > Output > glTF Material Output` | `(glTF Material Output)` | `(Output)` |
| addons/scene_gltf2, scene_gltf2.rst:954 | `Optional backwards compatibility … lighting units (cd, lx, nt). …` | none | `(cd, lx, nt)` **new** |
| addons/scene_gltf2, scene_gltf2.rst:1210 | same message | none | `(cd, lx, nt)` **new** |

In every case the old result came from the defect: only the last group escaped the false "enclosure", built
from the first `(` and the last `)` of the text. The new results follow the unchanged rules: the first exact
or source-fragment group in text order. The `(cd, lx, nt)` markers are a **side effect for the owner to decide**
(see Summary). The paragraph copies the English parenthetical literally, so it is not a reading hint, yet it
satisfies the existing source-fragment rule. Only the defect had hidden it.

Details: `$S/cp8/enclosure/html-marker-diff.txt`, `doctree-check.txt`.

## Summary

- **REPEAT JSON:** records checked 1,955 vi + 1,955 fr = 3,910 (56 documents each; 112 JSON files per
  language). Added 0, removed 0, modified 0. All 224 old/new files are byte-identical. All 224 are also
  byte-identical to the stored MIHR environment commits vi d7a7f65b / fr 0b4fc6e4. No REPEAT record needs
  updating.
- **JSON schema and occurrence identities:** unchanged (schema 1; fields `id, source_path, source_line,
  node_tagname, msgid, page, section_id, is_glossary`; every id and ordinal equal).
- **Reading-hint decisions:** 2 REPEAT records changed (vi, both in rig_features; the hint moved, no hint was
  added or removed); 0 in fr. 6 short-paragraph markers changed (vi): 4 moved, 2 added. Markers unchanged:
  vi 2,119, fr 198.
- **repeatable.po:** entries identical, checked through `sphinx_intl.catalog.load_po` (the reader find-replace
  uses) on msgid, msgctxt, msgstr, locations, auto comments and flags. vi has 1,330 entries (44 untranslated)
  and fr 1,330 (850 untranslated), none with a msgctxt. Only the header lines `# REPEAT revision:` and
  `POT-Creation-Date` differ, and they differ between any two fresh builds (random revision token and its time),
  so regeneration is **not required**.
- **repeatable_mismatch.txt (fr):** identical. vi writes none in either build.
- **Other artefacts:** `en/searchindex.pkl.gz` differs only in the order of locations inside records (equal as
  sets). This is the parallel read order, unrelated to this change (English has no hints). `.actual-static.json`
  differs in inode numbers only.
- **Full Manual (indicative only, no Sphinx build):** old vs new `classify_terminal_hint` on the raw msgstr of
  the 18,462 translated non-sentence messages of `locale/vi/LC_MESSAGES/blender_manual.po` (read only). 56
  decisions differ: 45 move, 11 go from none to a hint, 0 lose their hint. Raw RST markup is not the doctree
  text, so this only bounds the scale. See `full-catalogue-indicative.txt`.

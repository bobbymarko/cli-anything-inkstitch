# P1-34: fewer confirming troubleshoot runs for warning attribution

P1-23 settled every geometric tie by re-running troubleshoot on each tied element, about 1–2 s per run. Two engine-free steps now come first (`svg/issue_owner.py attribute`):

- **(a) Mined message → class table.** `schema/engine_warnings.json` lists, for every troubleshoot message name, the engine element classes that instantiate it. It is mined from `lib/elements/*.py` by `schema/extract.py extract_warning_owners` and pinned to a fresh extraction by `tests/test_issue_owner.py`. A candidate is dropped when none of the classes it becomes (`engine_classes`, mirroring `lib/elements/utils/nodes.py node_to_elements`, over-approximated) can raise the message.
- **(b) Outline beats area.** Among the remaining candidates, an element whose outline carries the point beats one whose closed area only contains it. Satin and stroke messages sit on a rail, rung or centre line.

Confirming runs still settle any tie left.

`attribution.py` → `attribution.txt`, against the same known answer as P1-23 (each element run alone), on all five reference designs:

| method | wrong | unresolved | confirming runs |
|---|---|---|---|
| P1-23 (geometry + confirm) | 0 / 21 | 0 | 8 |
| (a)+(b) only, no engine | 0 / 21 | 1 | 0 |
| **P1-34 (a)+(b) then confirm** | **0 / 21** | **0** | **2** |

The remaining tie is two auto-satin columns of the same letter in small_lettering, both on the point's outline. Only the engine can settle it.

The roadmap's guess that (a) alone would settle all five ties was wrong for cap_logo: the ring is a satin too, and its closed rails are read as an area that contains the letters. (b) settles that case.

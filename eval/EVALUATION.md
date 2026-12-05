# Evaluation report

Short version: on 46 hand-labeled documents, direct matches reach **precision 0.60 / recall 0.82**.
Indirect matches reach **precision 0 / recall 0** (6 labeled cases, none found). The sample is small,
so treat all numbers as indicative, not as a benchmark.

## 1. How the set was built

- 46 documents, picked by `python -m scripts.eval_sample` with a fixed random seed (42), so the
  sample can be rebuilt. The labeling sheet does not show what the tool found.
- Mix: 14 job postings containing a signal keyword, 14 postings with planning words but no keyword
  (possible indirect cases), 6 SEC filings (10-K / 10-Q), 12 likely negatives; the rest of the
  negatives came from the other groups. Companies are spread out (one document per company, except SEC).
- **36 negatives** (no signal, or not a manufacturer: restaurants, hospital, lab, staffing/IT roles).
  The task asks for at least 10.
- **10 documents carry signals**: 11 direct (document, signal) pairs and 6 indirect pairs.
- Labeling rule (seller's view): label a signal only if the text shows real, current pain. Generic duties
  ("manage inventory") and SEC "could / may" risk-factor wording do not count. Something that already
  happened ("shortages have had a negative impact") does count.
- Files: `labels.csv` (final labels and reasons), `documents.txt` (text shown while labeling),
  `labels.ai_draft.csv` (an earlier first-pass draft written by the coding assistant; it was **replaced**
  by the owner's labels and is not used in any number below).
- Metric unit: a match is a (document, signal) pair. Pattern signals ("several planner roles open")
  come from many postings, not one, so they are excluded from this per-document test.

## 2. Results

| | Before fixes | After round 1 | After round 2 (final) |
|---|---|---|---|
| Direct: tool found / correct / wrong / missed | 21 / 9 / 12 / 2 | 16 / 9 / 7 / 2 | 15 / 9 / 6 / 2 |
| **Direct precision** | 0.43 | 0.56 | **0.60** |
| **Direct recall** | 0.82 | 0.82 | **0.82** |
| Indirect: found / correct / wrong / missed | 1 / 0 / 1 / 6 | 2 / 0 / 2 / 6 | 1 / 0 / 1 / 6 |
| **Indirect precision / recall** | 0 / 0 | 0 / 0 | **0 / 0** |
| False positives on the 36 negatives | 10 | 6 | 4 |

Reports for each stage: `report_before_fixes.md`, `report_after_round1.md`, `report.md` (final, lists every disagreement).

What each round changed (all in config, no per-document rules):
1. Round 1: a document-level exclusion list per signal (software "Kanban" in Scrum/agile postings;
   restaurant "expeditor" jobs), and a rule that SEC sentences with "could / may / might" are risks,
   not pain, unless they say it already happened.
2. Round 2: the expedite keyword no longer matches "expedition", and the same hypothetical rule now
   also applies to LLM matches on SEC filings.

## 3. Three failure cases

**1. "Expeditor" roles that are not purchasing (Curtiss-Wright #39, Omterra #20, Texas Roadhouse #23).**
The tool says `emergency_purchases_expediting` because the word "Expeditor" appears. But the Curtiss-Wright
role moves material inside the plant, the Omterra role schedules quality inspections, and Texas Roadhouse
is a restaurant that our kitchen-word list did not catch. *Why:* a keyword cannot tell which kind of
expeditor the job is. Excluding more words would fit this sample, not the world. A proper fix needs the LLM
to judge the role, or a requirement for purchasing context (PO, supplier, vendor) in the same sentence.

**2. Financial wording that sounds like a mandate (Louisiana-Pacific #43).**
"$3 million of unfavorable inventory reduction impacts" matched `inventory_reduction_mandate`. It is a cost
line in an earnings table, not leadership asking for lower inventory. *Why:* the regex matches the phrase
"inventory reduction" and has no notion of who is asking for what. A similar case: Elwood #44 matched
`frequent_schedule_revisions` on "reschedule and expedite" purchase orders, which is not the production schedule.

**3. Indirect signals are almost never found (Recaro #28, Stratolaunch #33, Kiewit #34, Aluminum #11, Insight Global #1).**
Of 6 labeled indirect cases the tool found none. Causes, checked in the cached model answers:
- Adzuna gives only a short snippet (about 500 characters), so for Kiewit and Aluminum the model saw too little and returned nothing.
- Only 200 of 496 candidate documents are sent to the LLM (cost cap); Insight Global was cut.
- The prompt favors precision and says generic duties are not signals, so Recaro's "maintaining minimal
  inventory levels" was ignored.
- When the model and the keyword pass find the same signal, the model's copy is dropped as a duplicate.
- The model chose a different signal than the labeler for Stratolaunch (shortages vs supplier delays),
  which counts as both a miss and a false positive. This one is partly a judgment call.
Not a cause: the "no quote, no signal" check. It rejected nothing in these runs.

Also missed (direct recall): La-Z-Boy "shortages of such materials or parts" and Stereotaxis "including
shortages" never matched the keyword patterns. These are gaps in the regex list.

## 4. Limitations of this evaluation (read before trusting the numbers)

- **Small and single-labeler.** 46 documents, 10 with signals, one person's labels. One changed document
  moves precision by several points. Indirect recall rests on 6 cases.
- **Not a random sample.** Half of the job postings were chosen because they contain a keyword or planning
  words, and negatives were over-sampled, so precision here is not the precision you would see on all postings.
- **Tuned on the test set.** The round 1 and 2 fixes were designed after reading these same 46 documents'
  errors. The final numbers are therefore optimistic; no separate held-out set was labeled.
- **Truncated text.** Many Adzuna postings are cut off before the duties, so both the labeler and the model
  saw partial text. Greenhouse and Lever give full text but cover only 3 companies.
- **SEC risk language is hard.** The hypothetical-wording rule is a simple word list; it removes obvious
  "could" sentences and keeps realized ones, but it will miss subtle cases.

## 5. What I would do next

1. Label a second, held-out set of 40+ documents and measure without tuning.
2. Request full descriptions for the strongest Adzuna candidates (open the posting page, within the terms
   of use) so the LLM sees the duties.
3. Send every candidate to the LLM (raise the cap), and give the LLM the keyword result so it judges
   "is this really purchasing / a real mandate?" instead of finding from scratch.

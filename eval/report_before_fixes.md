# Evaluation report

Labeled documents: **46**  (negatives with no signal: **36**)

| Match type | Tool found | Correct (TP) | Wrong (FP) | Missed (FN) | Precision | Recall |
|---|---|---|---|---|---|---|
| Direct | 21 | 9 | 12 | 2 | 0.43 | 0.82 |
| Indirect | 1 | 0 | 1 | 6 | 0.00 | 0.00 |
| Any (type ignored) | 22 | 10 | 12 | 7 | 0.45 | 0.59 |

False positives on negative documents: **10**

Pattern signals (difficulty hiring planners) are excluded: they come from many postings, not one.

## Disagreements (use these to pick the 3 failure cases)

- **False positive**: #39 Curtiss-Wright Corporation: tool said `emergency_purchases_expediting` (direct, keyword, conf 0.85): "US-NY-East Farmingdale (TR) Full time JR14089 Expeditor We are looking for an Expeditor to join our Target Rock team!": States "Expeditor" directly.
- **False positive**: #32 Beer Barrel Pizza & Grill: tool said `emergency_purchases_expediting` (direct, keyword, conf 0.85): "Expeditors are required to communicate effectively and work in a fast-paced environment.": States "Expeditors" directly.
- **False positive**: #16 Compass Group, North America: tool said `emergency_purchases_expediting` (direct, keyword, conf 0.85): "Culinaire Culinaire We have an opening for on call FOOD EXPEDITOR/BUSSER positions.": States "EXPEDITOR" directly.
- **False positive**: #23 Texas Roadhouse: tool said `emergency_purchases_expediting` (direct, keyword, conf 0.85): "Bubba’s 33, part of the Texas Roadhouse brand family, is looking for an Expeditor who has an eye for detail and knows quality food when they see it.": States "Expeditor" directly.
- **False positive**: #29 Joey B's Food & Drink: tool said `emergency_purchases_expediting` (direct, keyword, conf 0.85): "Job Description Job Description The Expeditor is responsible for coordinating and organizing orders from the kitchen to ensure timely, accurate, and visually perfect dishes are delivered to guests.": States "Expeditor" directly.
- **False positive**: #30 Akaasa Technologies: tool said `pfep_kanban_implementation` (direct, keyword, conf 0.9): "-Make sure they have strong Kanban experience!": States "Kanban" directly.
- **False positive**: #44 Elwood Professional: tool said `frequent_schedule_revisions` (direct, keyword, conf 0.7): "Supply Chain Planner Details: Direct Hire position $ 65,000.00 to $ 70,000.00 / annually First Shift Place purchase orders as required based on demand and reschedule and expedite as demand changes.": States "reschedule" directly.
- **False positive**: #20 Omterra: tool said `emergency_purchases_expediting` (direct, keyword, conf 0.85): "Organization: Gas Services Business Unit: Central Full / Part time: Full-time Experience Level: Professional / Experienced A Snapshot of Your Day \ As Quality Expeditor, you will perform a variety of duties within the Quality Department with minimal supervision.": States "Expeditor" directly.
- **False positive**: #33 Stratolaunch: tool said `material_shortages_disrupt_production` (indirect, llm, conf 0.8): "Monitor shortages, backorders, delayed shipments, and other material constraints.": The role specifically monitors material shortages and constraints affecting operations.
- **False positive**: #43 LOUISIANA-PACIFIC CORP: tool said `inventory_reduction_mandate` (direct, keyword, conf 0.9): "increase in raw material, freight, and labor costs, along with $6 million of maintenance-related costs and $3 million of unfavorable inventory reduction impacts.": States "inventory reduction" directly.
- **False positive**: #13 BIOGEN INC.: tool said `material_shortages_disrupt_production` (direct, keyword, conf 0.9): "material shortages and other supply chain disruptions could result in product shortages or other difficulties and delays or increased costs in manufacturing or distributing our products.": States "material shortages" directly.
- **False positive**: #2 TOFUTTI BRANDS INC: tool said `emergency_purchases_expediting` (direct, keyword, conf 0.85): "The Audit Committee has delegated the pre-approval authority to its chairperson when expedition": States "expedition" directly.
- **Missed**: #34 Kiewit: you labeled `supplier_delays_manual_investigation` (indirect), tool found nothing
- **Missed**: #1 Insight Global: you labeled `supplier_delays_manual_investigation` (indirect), tool found nothing
- **Missed**: #28 Recaro Aircraft Seating Americas, Inc.: you labeled `frequent_schedule_revisions` (indirect), tool found nothing
- **Missed**: #28 Recaro Aircraft Seating Americas, Inc.: you labeled `inventory_reduction_mandate` (indirect), tool found nothing
- **Missed**: #33 Stratolaunch: you labeled `supplier_delays_manual_investigation` (indirect), tool found nothing
- **Missed**: #46 LA-Z-BOY INC: you labeled `material_shortages_disrupt_production` (direct), tool found nothing
- **Missed**: #21 Stereotaxis, Inc.: you labeled `material_shortages_disrupt_production` (direct), tool found nothing
- **Wrong type**: #11 Aluminum Product Manufacturer, Fabricator and Finisher: `excess_and_shortages_coexist` tool said direct, you said indirect
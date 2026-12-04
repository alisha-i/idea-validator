# Threshold tuning (labelled set)

**Before — T_go 70.0, T_no 50.0, floor 1.5** — agreement 57% (30 ideas), false GO 5

| expected ↓ / system → | GO | PIVOT | NO-GO | INSUFF. |
|---|---|---|---|---|
| GO | 5 | 5 | 1 | 0 |
| PIVOT | 3 | 5 | 2 | 0 |
| NO-GO | 2 | 0 | 5 | 0 |
| INSUFF. | 0 | 0 | 0 | 2 |

**After — T_go 77.5, T_no 50.0, floor 1.5** — agreement 53% (30 ideas), false GO 0

| expected ↓ / system → | GO | PIVOT | NO-GO | INSUFF. |
|---|---|---|---|---|
| GO | 1 | 9 | 1 | 0 |
| PIVOT | 0 | 8 | 2 | 0 |
| NO-GO | 0 | 2 | 5 | 0 |
| INSUFF. | 0 | 0 | 0 | 2 |

Leave-one-out agreement 53% (false GO 0): the honest estimate for new ideas.

| T_go | agreement | false GO | missed GO |
|---|---|---|---|
| 65.0 | 60% | 5 | 5 |
| 67.5 | 57% | 5 | 6 |
| 70.0 | 57% | 5 | 6 |
| 72.5 | 53% | 3 | 7 |
| 75.0 | 50% | 2 | 9 |
| 77.5 | 53% | 0 | 10 |
| 80.0 | 53% | 0 | 10 |

# Why is the profit margin only 3.2%? A retail sales case study

**Question:** The business sold about 24.4 million in two years but kept only about 3.2% as profit. Where is the profit being lost, and what should be done first?

**Data:** Practice retail dataset with 555 order rows, covering January 2023 to December 2024. After cleaning there were 540 orders (15 duplicates removed, text dates fixed, region spellings merged). Margin below means profit divided by sales, using the 522 orders that have a profit value.

**Tools:** My Automated Data Analyst app (Python, Streamlit) for cleaning and first-pass flags, then pandas and SQL to confirm every number by hand.

## Short answer

1. **Discounts above 10% erase the profit.** Orders at 30% discount lost money, and together they wiped out about a quarter of the profit the rest of the business made.
2. **Furniture loses money**, mainly Tables and Bookcases.
3. **South's weak margin is mostly one order.** It looked like a regional problem, but one bulk order explains most of it.

## Finding 1: margin falls as discount rises

| Discount | Orders | Sales | Profit | Margin |
|---|---|---|---|---|
| 0% | 200 | 9,286,210 | 726,470 | 7.8% |
| 1–10% | 119 | 4,903,149 | 222,747 | 4.5% |
| 11–20% | 130 | 7,236,069 | 1,257 | 0.0% |
| 30% | 73 | 2,711,996 | -189,283 | -7.0% |

- Orders with a discount above 10% are 39% of orders and 41% of sales, yet together they lost about 188,000.
- The 73 orders at 30% discount lost 189,283, roughly 25% of the total profit of 761,192.
- 127 of 522 orders (24%) lose money. Their average discount is 17%, against 8% on profitable orders.
- The correlation between discount and profit is -0.33. This shows the two move in opposite directions, not that discounts cause the loss.

## Finding 2: Furniture is the only loss-making category

- Furniture has 6.0 million in sales (25% of the total) but a profit of -97,398, a margin of -1.6%.
- Tables (-55,726) and Bookcases (-84,285) are the two loss-making sub-categories.
- Furniture is thin even without discounts (1.3% margin at 0% discount). At 1–10% it turns negative, and at 30% it reaches -14.7%.
- Technology brings 74% of sales and 107% of total profit, so the business depends heavily on it.

## Finding 3: South's low margin comes from one order

South has the largest sales (9.2 million, 38% of the total) but the weakest margin (1.9%, against 5.0% in North, 3.7% in East and 3.1% in West).

One order explains most of it: **ORD-10184**, 400 printers at 9,000 each, worth 3.6 million (14.7% of all sales), with a profit of -2,046.

| | With ORD-10184 | Without it |
|---|---|---|
| South margin | 1.9% | **3.2%** |
| South share of sales | 38% | 27% |
| Overall margin | 3.2% | 3.7% |

Without that order, South is in line with the other regions. A second bulk order, ORD-10260 (250 bookcases in West, 1.75 million, profit -352), also earns almost nothing. Together the two orders are 22% of all sales.

## Recommendations

1. **Put an approval rule on discounts above 10%, starting with the 30% tier.** Test whether sales hold at 10–15%. Bringing the 73 orders at 30% to break-even would add about 25% to total profit. This assumes the same orders would still sell, which a pilot would need to confirm.
2. **Review Furniture pricing and costs**, starting with Tables and Bookcases, because Furniture loses money at almost every discount level.
3. **Verify ORD-10184 and ORD-10260** with the sales team. They could be data-entry errors or genuine one-off deals, and either way they distort regional margins and monthly trends.
4. **Decide how returns are treated.** 108 orders (12.8% of sales) are marked "Returned" but are still counted as sales and profit.

## Limits of this analysis

- It covers two years of practice data and has no cost data, so I cannot say why Furniture is unprofitable, only where.
- Discount levels were not assigned in a controlled test, so the results compare orders and do not prove cause.
- 18 orders (296,300 in sales) have no profit value and are left out of margin calculations.
- Customers might not have bought at all without the discounts, so the 25% figure is an upper bound.

## How the tool and I split the work

The app cleaned the file and raised the leads: "Furniture below zero", "profit margin weakest in South", "Discount tends to be higher when Profit is lower", and 4 quantity outliers. I then checked each lead by hand. That check showed that the South result came from a single order, so the tool's first suggestion needed a correction before it could be reported.

## SQL to reproduce the discount table

Load the cleaned CSV from the app into SQLite as a table called `sales`, then run:

```sql
SELECT
  CASE WHEN Discount = 0    THEN '0%'
       WHEN Discount <= 0.10 THEN '1-10%'
       WHEN Discount <= 0.20 THEN '11-20%'
       ELSE '30%' END                          AS discount_band,
  COUNT(*)                                     AS orders,
  SUM(Sales)                                   AS sales,
  SUM(Profit)                                  AS profit,
  ROUND(SUM(Profit) * 1.0 / SUM(Sales), 4)     AS margin
FROM sales
WHERE Profit IS NOT NULL
GROUP BY discount_band
ORDER BY MIN(Discount);
```

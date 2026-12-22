-- Q1 Sales, profit and margin by region
SELECT region,
       COUNT(*)                              AS orders,
       ROUND(SUM(sales))                     AS sales,
       ROUND(SUM(profit))                    AS profit,
       ROUND(SUM(profit) * 1.0 / SUM(sales), 4) AS margin
FROM sales
WHERE profit IS NOT NULL
GROUP BY region
ORDER BY margin DESC;

-- Q2 Top 5 sub-categories by profit
SELECT sub_category, ROUND(SUM(profit)) AS profit
FROM sales
GROUP BY sub_category
ORDER BY profit DESC
LIMIT 5;

-- Q3 Monthly sales (first 6 months shown)
SELECT strftime('%Y-%m', order_date) AS month, ROUND(SUM(sales)) AS sales
FROM sales
GROUP BY month
ORDER BY month
LIMIT 6;

-- Q4 Loss-making orders by category
SELECT category, COUNT(*) AS loss_orders, ROUND(SUM(profit)) AS total_loss
FROM sales
WHERE profit < 0
GROUP BY category
ORDER BY total_loss;

-- Q5 Rank sub-categories by profit inside each category (window function)
SELECT category, sub_category,
       ROUND(SUM(profit)) AS profit,
       RANK() OVER (PARTITION BY category ORDER BY SUM(profit) DESC) AS rank_in_category
FROM sales
GROUP BY category, sub_category
ORDER BY category, rank_in_category;

-- Q6 Month-over-month sales growth (LAG), first 6 months
WITH monthly AS (
    SELECT strftime('%Y-%m', order_date) AS month, SUM(sales) AS sales
    FROM sales
    GROUP BY month
)
SELECT month,
       ROUND(sales) AS sales,
       ROUND((sales - LAG(sales) OVER (ORDER BY month)) * 100.0
             / LAG(sales) OVER (ORDER BY month), 1) AS growth_pct
FROM monthly
ORDER BY month
LIMIT 6;

-- Q7 Orders more than 5 times the average order (subquery)
SELECT order_id, region, category, ROUND(sales) AS sales
FROM sales
WHERE sales > 5 * (SELECT AVG(sales) FROM sales)
ORDER BY sales DESC;

-- Q8 Top 5 customers by total sales
SELECT customer_name, COUNT(*) AS orders, ROUND(SUM(sales)) AS sales
FROM sales
GROUP BY customer_name
ORDER BY sales DESC
LIMIT 5;
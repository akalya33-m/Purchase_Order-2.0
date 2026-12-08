# Vue 3 + Vite

This template should help get you started developing with Vue 3 in Vite. The template uses Vue 3 `<script setup>` SFCs, check out the [script setup docs](https://v3.vuejs.org/api/sfc-script-setup.html#sfc-script-setup) to learn more.

Learn more about IDE Support for Vue in the [Vue Docs Scaling up Guide](https://vuejs.org/guide/scaling-up/tooling.html#ide-support).

## Owner sales dashboard

Open **Admin & Inventory Control**, sign in, and select **Sales & Customer
Report**. Select a date range and choose **Apply Dates**. The four cards show
items ranked by units sold, customers ranked by bill count, monthly sales
including GST, and estimated gross profit. Select a card for its graph and use
the page buttons to see additional items, customers, or months. The previous
customer activity reports remain under **More customer insights**.

Profit uses current catalog purchase costs, not historical costs. It subtracts
those costs from sales before GST and excludes lines with missing, zero, or
ambiguous costs. The dashboard shows how many lines are included; expenses and
returns are not included. Sales for partial months include only selected dates.

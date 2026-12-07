<template>
  <div class="owner-report">
    <!-- Loading and error states replace report content until data is available. -->
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p v-else-if="loading" class="notice">Loading dashboard...</p>
    <template v-else-if="report">
      <!-- Clickable summary cards select the detailed ranking or estimate below. -->
      <div class="cards">
        <button class="card blue" :class="{ selected: selected === 'items' }" :aria-pressed="selected === 'items'" @click="selected = 'items'">
          <span class="icon">📦</span><span>Most purchased item</span>
          <strong>{{ topItem ? topItem.name : 'No sales yet' }}</strong>
          <small>{{ topItem ? `${number(topItem.quantity)} units sold` : '—' }}</small>
        </button>
        <button class="card gold" :class="{ selected: selected === 'customers' }" :aria-pressed="selected === 'customers'" @click="selected = 'customers'">
          <span class="icon">🏆</span><span>Most frequent customer</span>
          <strong>{{ topCustomer ? topCustomer.name : 'No sales yet' }}</strong>
          <small>{{ topCustomer ? `${number(topCustomer.bills)} bills` : '—' }}</small>
        </button>
        <button class="card purple" :class="{ selected: selected === 'months' }" :aria-pressed="selected === 'months'" @click="selected = 'months'">
          <span class="icon">📈</span><span>Sales in selected period</span>
          <strong>{{ money(totalSales) }}</strong><small>Including GST</small>
        </button>
        <button class="card green" :class="{ selected: selected === 'profit' }" :aria-pressed="selected === 'profit'" @click="selected = 'profit'">
          <span class="icon">💰</span><span>Estimated gross profit</span>
          <strong>{{ profit.estimated_gross_profit == null ? 'Not available' : money(profit.estimated_gross_profit) }}</strong>
          <small>{{ profit.covered_lines }} / {{ profit.total_lines }} bill lines have a known cost</small>
        </button>
      </div>

      <!-- The selected card determines which ranked list, monthly chart, or profit view appears. -->
      <section class="detail">
        <template v-if="selected === 'items' || selected === 'customers'">
          <h4>{{ selected === 'items' ? '📦 Most purchased items' : '🏆 Most frequent customers' }}</h4>
          <p class="subtitle">{{ selected === 'items' ? 'Ranked by units sold' : 'Ranked by number of bills' }}</p>
          <div v-if="visibleRanks.length" class="ranking">
            <div v-for="(row, index) in visibleRanks" :key="selected === 'items' ? row.name : row.id" class="row">
              <span class="rank">{{ rankPage * pageSize + index + 1 }}</span>
              <div class="rank-content">
                <div class="rank-heading">
                  <strong>{{ row.name }}</strong>
                  <b>{{ selected === 'items' ? `${number(row.quantity)} units` : `${number(row.bills)} bills` }}</b>
                </div>
                <div class="track"><div class="bar" :class="selected" :style="{ width: width(selected === 'items' ? row.quantity : row.bills, maxRank) }"></div></div>
                <small>{{ selected === 'customers' ? `${row.id} · ` : '' }}{{ money(row.sales) }} billed</small>
              </div>
            </div>
          </div>
          <p v-else class="notice">No {{ selected === 'items' ? 'items sold' : 'customer bills' }} in this period.</p>
          <div v-if="rankPages > 1" class="pagination">
            <button :disabled="rankPage === 0" @click="rankPage--">← Previous</button>
            <span>{{ rankPage + 1 }} / {{ rankPages }}</span>
            <button :disabled="rankPage + 1 >= rankPages" @click="rankPage++">Next →</button>
          </div>
        </template>

        <template v-else-if="selected === 'months'">
          <h4>📈 Monthly sales</h4>
          <p class="subtitle">Including GST · Partial months show only selected dates</p>
          <div v-if="visibleMonths.length" class="month-chart" role="img" aria-label="Monthly sales bar chart">
            <div v-for="month in visibleMonths" :key="month.month" class="month-column">
              <strong>{{ money(month.sales) }}</strong>
              <div class="month-space"><div class="month-bar" :style="{ height: width(month.sales, maxMonth) }" :title="`${monthLabel(month.month)}: ${money(month.sales)}, ${month.bills} bills`"></div></div>
              <span>{{ monthLabel(month.month) }}</span><small>{{ month.bills }} bills</small>
            </div>
          </div>
          <p v-else class="notice">No months in this period.</p>
          <div v-if="monthPages > 1" class="pagination">
            <button :disabled="monthPage === 0" @click="monthPage--">← Previous</button>
            <span>{{ monthPage + 1 }} / {{ monthPages }}</span>
            <button :disabled="monthPage + 1 >= monthPages" @click="monthPage++">Next →</button>
          </div>
        </template>

        <template v-else>
          <h4>💰 Estimated gross profit</h4>
          <p class="subtitle">Sales before GST minus today's purchase costs</p>
          <div v-if="profit.covered_lines" class="profit-chart">
            <div v-for="entry in profitBars" :key="entry.label" class="profit-row">
              <div class="rank-heading"><strong>{{ entry.label }}</strong><b>{{ money(entry.value) }}</b></div>
              <div class="track"><div class="bar" :class="entry.className" :style="{ width: width(entry.value, maxProfitBar) }"></div></div>
            </div>
            <div class="equation"><span>{{ money(profit.covered_sales) }} sales</span><span>−</span><span>{{ money(profit.estimated_cost) }} cost</span><span>=</span><strong>{{ money(profit.estimated_gross_profit) }}</strong></div>
          </div>
          <p v-else class="notice">{{ profit.total_lines ? 'No purchase costs are available for the sold items.' : 'No sales in this period.' }}</p>
          <div class="coverage" :class="{ incomplete: profit.covered_lines < profit.total_lines }">
            {{ profit.covered_lines }} of {{ profit.total_lines }} sold lines included.
            <span v-if="profit.covered_lines < profit.total_lines">Missing or ambiguous costs are excluded, so this is not total profit.</span>
            Current costs can differ from historical costs. Expenses and returns are not included.
          </div>
        </template>
      </section>
    </template>
  </div>
</template>

<script>
import { apiFetch } from '../api.js'

export default {
  name: 'OwnerSalesDashboard',
  // The parent supplies the selected report interval and the authenticated admin session.
  props: {
    fromDate: { type: String, required: true },
    toDate: { type: String, required: true },
    role: { type: String, required: true },
    password: { type: String, required: true }
  },
  // Pagination and selected-card state are local presentation choices, not server data.
  data() {
    return { report: null, loading: false, error: '', selected: 'items', rankPage: 0, monthPage: 0, pageSize: 8 };
  },
  // Keep the summary and chart scales derived from the loaded report response.
  computed: {
    topItem() { return this.report.items[0]; },
    topCustomer() { return this.report.customers[0]; },
    totalSales() { return this.report.months.reduce((sum, month) => sum + Number(month.sales), 0); },
    profit() { return this.report.profit; },
    ranks() { return this.selected === 'items' ? this.report.items : this.report.customers; },
    rankPages() { return Math.ceil(this.ranks.length / this.pageSize); },
    visibleRanks() { return this.ranks.slice(this.rankPage * this.pageSize, (this.rankPage + 1) * this.pageSize); },
    maxRank() { return this.ranks.length ? Number(this.selected === 'items' ? this.ranks[0].quantity : this.ranks[0].bills) : 0; },
    monthPages() { return Math.ceil(this.report.months.length / 6); },
    visibleMonths() { return this.report.months.slice(this.monthPage * 6, (this.monthPage + 1) * 6); },
    maxMonth() { return Math.max(0, ...this.report.months.map(month => Number(month.sales))); },
    profitBars() {
      return [
        { label: 'Sales before GST', value: this.profit.covered_sales, className: 'sales' },
        { label: 'Estimated item cost', value: this.profit.estimated_cost, className: 'cost' }
      ];
    },
    maxProfitBar() { return Math.max(0, this.profit.covered_sales, this.profit.estimated_cost); }
  },
  watch: {
    selected() { this.rankPage = 0; }
  },
  mounted() { this.load(); },
  methods: {
    // Load the protected report whenever this date-scoped dashboard is created.
    async load() {
      this.loading = true;
      this.error = '';
      try {
        const params = new URLSearchParams({ from_date: this.fromDate, to_date: this.toDate });
        const response = await apiFetch(`/api/admin/reports/owner?${params}`, {
          headers: { 'X-Admin-Role': this.role, 'X-Admin-Password': this.password }
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || 'Unable to load the owner dashboard.');
        this.report = data;
      } catch (error) {
        this.error = error.message || 'Unable to load the owner dashboard.';
      } finally {
        this.loading = false;
      }
    },
    // Formatting helpers keep displayed totals and chart dimensions consistent.
    width(value, max) { return `${max > 0 ? Math.max(0, Math.min(100, Number(value) / max * 100)) : 0}%`; },
    number(value) { return Number(value).toLocaleString('en-IN'); },
    money(value) { return `₹${Number(value).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`; },
    monthLabel(value) { return new Date(`${value}T00:00:00`).toLocaleDateString('en-IN', { month: 'short', year: 'numeric' }); }
  }
}
</script>

<style scoped>
/* Summary cards and detail panels establish the dashboard's responsive layout. */
.owner-report { text-align: left; }
.cards { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.card { display: flex; flex-direction: column; align-items: flex-start; gap: 7px; min-width: 0; padding: 18px; border: 1px solid #334155; border-radius: 14px; background: #1e293b; color: #cbd5e1; text-align: left; cursor: pointer; }
.card:hover, .card.selected { border-color: #60a5fa; background: #223451; }
.card:focus-visible { outline: 3px solid #93c5fd; outline-offset: 2px; }
.card strong { color: #fff; font-size: 1.15rem; overflow-wrap: anywhere; }
.card span:not(.icon), .card small { font-size: 0.8rem; }
.icon { font-size: 1.6rem; }
.detail { margin: 14px 0 24px; padding: 22px; background: #1e293b; border: 1px solid #334155; border-radius: 14px; }
.detail h4 { color: #f8fafc; font-size: 1.15rem; }
.subtitle, .rank-content small { color: #a7b6cc; font-size: 0.8rem; }
.subtitle { margin: 5px 0 20px; }
.ranking, .profit-chart { display: grid; gap: 15px; }
.row { display: flex; gap: 12px; align-items: flex-start; }
.rank { display: grid; place-items: center; flex: 0 0 30px; height: 30px; border-radius: 50%; background: #334155; font-weight: 700; }
.row:first-child .rank { background: #a16207; }
.rank-content { flex: 1; min-width: 0; }
.rank-heading { display: flex; justify-content: space-between; gap: 12px; margin-bottom: 7px; font-size: 0.9rem; }
.rank-heading strong { overflow-wrap: anywhere; }
.rank-heading b { white-space: nowrap; color: #f8fafc; }
.track { height: 13px; overflow: hidden; border-radius: 10px; background: #0f172a; }
.bar { height: 100%; border-radius: inherit; }
.bar.items, .bar.sales { background: #38bdf8; }
.bar.customers { background: #fbbf24; }
.bar.cost { background: #fb7185; }
/* Monthly bars, pagination, profit coverage, and status messages. */
.rank-content small { display: block; margin-top: 5px; }
.month-chart { display: flex; gap: 14px; overflow-x: auto; padding: 8px 0; }
.month-column { display: flex; flex: 1 0 100px; flex-direction: column; align-items: center; gap: 7px; color: #cbd5e1; font-size: 0.8rem; text-align: center; }
.month-column strong { color: #fff; font-size: 0.8rem; }
.month-space { display: flex; align-items: flex-end; justify-content: center; width: 100%; height: 170px; border-bottom: 1px solid #64748b; background: repeating-linear-gradient(to top, transparent 0, transparent 41px, #334155 42px, transparent 43px); }
.month-bar { width: 55%; max-width: 55px; border-radius: 6px 6px 0 0; background: #a78bfa; }
.pagination { display: flex; justify-content: center; align-items: center; gap: 12px; margin-top: 18px; color: #cbd5e1; }
.pagination button { padding: 7px 12px; border: 1px solid #475569; border-radius: 7px; background: #0f172a; color: #fff; cursor: pointer; }
.pagination button:disabled { opacity: 0.45; cursor: default; }
.equation { display: flex; flex-wrap: wrap; align-items: center; gap: 9px; color: #cbd5e1; margin: 5px 0; }
.equation strong { color: #6ee7b7; font-size: 1.1rem; }
.coverage { margin-top: 16px; padding: 12px; border-radius: 8px; background: #172e32; color: #a7f3d0; font-size: 0.83rem; line-height: 1.5; }
.coverage.incomplete { background: #422e19; color: #fde68a; }
.notice { color: #cbd5e1; padding: 20px 0; }
.error { color: #fca5a5; }
@media (max-width: 900px) { .cards { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 480px) { .cards { gap: 8px; } .card { padding: 12px; } .detail { padding: 15px; } }
</style>

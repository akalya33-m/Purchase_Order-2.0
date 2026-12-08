<template>
  <div class="card-glass">
    <div v-if="!accessGranted" class="modal-overlay">
      <div class="modal-card">
        <button type="button" class="modal-close" aria-label="Close admin access" @click="closeAccess">×</button>
        <h4>🔐 Access Admin Panel</h4>
        <p>Select role and enter password to continue.</p>
        <select v-model="entryRole" class="modal-input">
          <option value="admin">Admin</option>
          <option value="authorized_person">Authorized Person</option>
        </select>
        <input
          type="password"
          v-model="entryPassword"
          placeholder="Enter Password"
          class="modal-input"
          @keyup.enter="verifyEntryAccess"
        />
        <div class="modal-actions">
          <button class="btn-primary" @click="verifyEntryAccess">Enter Admin Page</button>
        </div>
        <p v-if="entryError" class="error-text">{{ entryError }}</p>
      </div>
    </div>

    <template v-if="accessGranted">
    <h3>Admin Control & Inventory Management</h3>

    <!-- Navigation Tabs -->
    <div class="tab-bar">
      <button :class="{ active: activeTab === 'stock' }" @click="activeTab = 'stock'">
        📦 Stock Inventory Management
      </button>
      <button :class="{ active: activeTab === 'add' }" @click="activeTab = 'add'">
        ➕ Add New Catalog Item
      </button>
      <button :class="{ active: activeTab === 'supplier' }" @click="activeTab = 'supplier'">
        🧾 Supplier Bill Upload
      </button>
      <button :class="{ active: activeTab === 'customer' }" @click="activeTab = 'customer'">
        👤 Register/Manage Customer
      </button>
      <button :class="{ active: activeTab === 'audit' }" @click="activeTab = 'audit'">
        📋 Audit History Logs
      </button>
      <button :class="{ active: activeTab === 'reports' }" @click="openSalesReport">
        📊 Sales & Customer Report
      </button>
    </div>

    <!-- TAB 1: STOCK INVENTORY & GST EDITING -->
    <div v-show="activeTab === 'stock'" class="admin-section">
      <h4>Godown Stock Catalog</h4>
      <p class="section-desc">Modify quantities, unit prices, or GST percentages directly. Click "Save Changes" to authorize with password.</p>
      
      <table class="styled-table">
        <thead>
          <tr>
            <th>ID</th>
            <th>Item Name</th>
            <th>Stock Qty</th>
            <th>Selling Price (₹)</th>
            <th>GST %</th>
            <th>Buying Price (₹)</th>
            <th>Update</th>
            <th>Delete</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="s in stock" :key="s.id">
            <td>{{ s.id }}</td>
            <td><strong>{{ s.item }}</strong> <span v-if="Number(s.price) <= 0" class="badge pending">Set price & GST</span></td>
            <td><input type="number" v-model.number="s.quantity" class="inline-input" min="0" /></td>
            <td><input type="number" step="0.01" v-model.number="s.price" class="inline-input" min="0" /></td>
            <td><input type="number" step="0.01" v-model.number="s.gst_percentage" class="inline-input" min="0" />%</td>
            <td>{{ s.cost_price != null ? s.cost_price : '-' }}</td>
            <td>
              <button class="btn-success" @click="executeStockAction('update', s)">Save Changes</button>
            </td>
            <td>
              <button class="btn-danger" @click="requestDelete(s)">Delete Item</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- TAB 2: ADD NEW ITEM TO CATALOG (UNLIMITED) -->
    <div v-show="activeTab === 'add'" class="admin-section">
      <h4>Add Unlimited New Items to Catalog</h4>
      <div class="grid-form">
        <div class="form-group">
          <label>Item Name *</label>
          <input v-model="newItem.item" placeholder="e.g. Marker Pen Black" />
        </div>
        <div class="form-group">
          <label>Initial Quantity *</label>
          <input type="number" v-model.number="newItem.quantity" placeholder="100" min="0" />
        </div>
        <div class="form-group">
          <label>Price per Unit (₹) *</label>
          <input type="number" step="0.01" v-model.number="newItem.price" placeholder="25.00" min="0" />
        </div>
        <div class="form-group">
          <label>GST Percentage (%) *</label>
          <input type="number" step="0.01" v-model.number="newItem.gst_percentage" placeholder="18.00" min="0" />
        </div>
      </div>
      <button class="btn-primary" @click="executeStockAction('add')">Add Item to Inventory</button>
    </div>

    <!-- TAB 2B: SUPPLIER BILL UPLOAD (separate component) -->
    <div v-if="activeTab === 'supplier'" class="admin-section">
      <SupplierBillPanel :token="sessionToken" @stock-updated="loadAdminData" />
    </div>

    <!-- TAB 3: REGISTER / COMPLETE CUSTOMER PROFILE -->
    <div v-show="activeTab === 'customer'" class="admin-section">
      <h4>Register or Update Customer Profile</h4>
      <div class="grid-form">
        <div class="form-group">
          <label>Customer ID *</label>
          <input v-model="custForm.id" placeholder="e.g. CUST-1001" />
        </div>
        <div class="form-group">
          <label>Customer Name *</label>
          <input v-model="custForm.name" placeholder="Full Name" />
        </div>
        <div class="form-group">
          <label>Email Address *</label>
          <input v-model="custForm.email" placeholder="email@example.com" />
        </div>
        <div class="form-group">
          <label>GST Number (Optional)</label>
          <input v-model="custForm.gst_number" placeholder="22AAAAA0000A1Z5" />
        </div>
        <div class="form-group full-width">
          <label>House Address 1</label>
          <textarea v-model="custForm.address" placeholder="Full Street Address, City, State"></textarea>
        </div>
        <div class="form-group full-width">
          <label>House Address 2 (Optional)</label>
          <textarea v-model="custForm.address2" placeholder="Second Street Address, City, State"></textarea>
        </div>
      </div>
      <button class="btn-primary" @click="registerCustomer">Save Profile</button>
    </div>

    <!-- TAB 4: AUDIT HISTORY LOGS -->
    <div v-show="activeTab === 'audit'" class="admin-section">
      <h4>Order & Stock Edit Audit History</h4>
      <table class="styled-table">
        <thead>
          <tr>
            <th>Bill Number</th>
            <th>Stage</th>
            <th>Item</th>
            <th>Old Quantity</th>
            <th>New Quantity</th>
            <th>Stock Delta</th>
            <th>Timestamp</th>
          </tr>
        </thead>
        <tbody>
              <tr v-for="a in audit" :key="a.id">
                <td>{{ a.bill_number }}</td>
                <td><span class="badge">{{ a.edit_stage }}</span></td>
                <td>{{ a.item_name }}</td>
                <td>{{ a.old_quantity }}</td>
                <td>{{ a.new_quantity }}</td>
                <td>{{ a.delta_stock }}</td>
                <td>{{ new Date(a.edited_at).toLocaleString() }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="activeTab === 'reports'" class="admin-section sales-report">
      <div class="report-heading">
        <div>
          <h4>Sales & Customer Insights</h4>
          <p class="section-desc">See what customers consider, purchase, remove, and return for.</p>
        </div>
        <div class="report-filters">
          <label>From <input type="date" v-model="reportStartDate" /></label>
          <label>To <input type="date" v-model="reportEndDate" /></label>
          <button class="btn-primary" :disabled="reportLoading" @click="loadSalesReport">
            {{ reportLoading ? 'Loading...' : 'Apply Dates' }}
          </button>
        </div>
      </div>

      <p v-if="reportError" class="report-error" role="alert">{{ reportError }}</p>
      <OwnerSalesDashboard
        v-if="appliedReportDates"
        :key="appliedReportDates.key"
        :from-date="appliedReportDates.from"
        :to-date="appliedReportDates.to"
        :token="sessionToken"
      />
      <details class="additional-insights">
        <summary>More customer insights</summary>
      <p v-if="reportLoading && !salesReport" class="report-empty">Loading report data...</p>

      <template v-if="salesReport">
        <div class="report-kpis">
          <article class="report-kpi">
            <span>Gross sales (incl. GST)</span>
            <strong>₹{{ Number(salesReport.summary.revenue).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) }}</strong>
          </article>
          <article class="report-kpi">
            <span>Completed bills</span>
            <strong>{{ salesReport.summary.order_count }}</strong>
          </article>
          <article class="report-kpi">
            <span>Average bill value</span>
            <strong>₹{{ Number(salesReport.summary.average_order_value).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) }}</strong>
          </article>
          <article class="report-kpi">
            <span>GST collected</span>
            <strong>₹{{ Number(salesReport.summary.gst_collected).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) }}</strong>
          </article>
        </div>

        <div class="report-grid">
          <section class="report-card">
            <h5>Sales over time</h5>
            <p class="report-help">Daily billed revenue for the selected period.</p>
            <div v-if="salesReport.daily_sales.length" class="report-bars">
              <div v-for="row in salesReport.daily_sales" :key="row.date" class="report-bar-row">
                <span class="report-bar-label">{{ formatReportDate(row.date) }}</span>
                <div class="report-bar-track"><div class="report-bar sales-bar" :style="{ width: reportBarWidth(row.revenue, maxDailyRevenue) }"></div></div>
                <strong>₹{{ Number(row.revenue).toLocaleString('en-IN', { maximumFractionDigits: 0 }) }}</strong>
              </div>
            </div>
            <p v-else class="report-empty">No completed bills in this date range.</p>
          </section>

          <section class="report-card">
            <h5>Order journey</h5>
            <p class="report-help">Each bar shows sessions that reached that step.</p>
            <div v-for="stage in funnelStages" :key="stage.key" class="report-bar-row">
              <span class="report-bar-label">{{ stage.label }}</span>
              <div class="report-bar-track"><div class="report-bar" :class="stage.color" :style="{ width: reportBarWidth(salesReport.funnel[stage.key], salesReport.funnel.started) }"></div></div>
              <strong>{{ salesReport.funnel[stage.key] }}</strong>
            </div>
            <p class="report-help">“Not completed” means no bill after 30 minutes without activity; recent sessions are not counted as abandoned yet.</p>
          </section>

          <section class="report-card">
            <h5>Searches, requests vs. purchases</h5>
            <p class="report-help">Search sessions are compared with requested and billed units.</p>
            <div v-if="salesReport.top_items.length" class="report-bars">
              <div v-for="item in salesReport.top_items" :key="item.item_name" class="interest-row">
                <strong class="interest-name">{{ item.item_name }}</strong>
                <div class="interest-value"><span>Searched {{ item.searched_sessions }} sessions</span><div class="report-bar-track"><div class="report-bar searched-bar" :style="{ width: reportBarWidth(item.searched_sessions, maxItemInterest) }"></div></div></div>
                <div class="interest-value"><span>Requested {{ item.requested_quantity }}</span><div class="report-bar-track"><div class="report-bar requested-bar" :style="{ width: reportBarWidth(item.requested_quantity, maxItemInterest) }"></div></div></div>
                <div class="interest-value"><span>Purchased {{ item.purchased_quantity }} · ₹{{ Number(item.sales_value).toLocaleString('en-IN', { maximumFractionDigits: 0 }) }}</span><div class="report-bar-track"><div class="report-bar purchased-bar" :style="{ width: reportBarWidth(item.purchased_quantity, maxItemInterest) }"></div></div></div>
              </div>
            </div>
            <p v-else class="report-empty">No item requests or purchases in this date range.</p>
            <div class="report-legend"><span><i class="legend-searched"></i> Searched sessions</span><span><i class="legend-requested"></i> Requested units</span><span><i class="legend-purchased"></i> Purchased units</span></div>
          </section>

          <section class="report-card">
            <h5>Items often removed or reduced</h5>
            <p class="report-help">Quantities taken out of carts before billing; use as a signal to investigate.</p>
            <div v-if="salesReport.removed_items.length" class="report-bars">
              <div v-for="item in salesReport.removed_items" :key="item.item_name" class="report-bar-row">
                <span class="report-bar-label">{{ item.item_name }}</span>
                <div class="report-bar-track"><div class="report-bar removed-bar" :style="{ width: reportBarWidth(item.quantity, maxRemovedQuantity) }"></div></div>
                <strong>{{ item.quantity }}</strong>
              </div>
            </div>
            <p v-else class="report-empty">No item removals or reductions recorded in this period.</p>
          </section>

          <section class="report-card">
            <h5>Requested items not fulfilled</h5>
            <p class="report-help">Separates stock problems, catalog matching gaps, and requests customers skipped.</p>
            <div v-if="salesReport.unfulfilled_items.length" class="report-bars">
              <div v-for="item in salesReport.unfulfilled_items" :key="item.item_name" class="interest-row">
                <strong class="interest-name">{{ item.item_name }} · {{ item.request_count }} sessions</strong>
                <div class="interest-value unfulfilled-value"><span>Out of stock</span><div class="report-bar-track"><div class="report-bar unavailable-bar" :style="{ width: reportBarWidth(item.unavailable_count, maxUnfulfilledCount) }"></div></div><b>{{ item.unavailable_count }}</b></div>
                <div class="interest-value unfulfilled-value"><span>No match</span><div class="report-bar-track"><div class="report-bar unmatched-bar" :style="{ width: reportBarWidth(item.unmatched_count, maxUnfulfilledCount) }"></div></div><b>{{ item.unmatched_count }}</b></div>
                <div class="interest-value unfulfilled-value"><span>Skipped</span><div class="report-bar-track"><div class="report-bar skipped-bar" :style="{ width: reportBarWidth(item.skipped_count, maxUnfulfilledCount) }"></div></div><b>{{ item.skipped_count }}</b></div>
              </div>
            </div>
            <p v-else class="report-empty">No unavailable, unmatched, or skipped item requests recorded.</p>
          </section>

          <section class="report-card">
            <h5>Order method</h5>
            <p class="report-help">Customer sessions that selected each ordering method.</p>
            <div v-if="salesReport.channels.length" class="report-bars">
              <div v-for="channel in salesReport.channels" :key="channel.channel" class="report-bar-row">
                <span class="report-bar-label">{{ channel.channel === 'ocr' ? 'OCR order' : 'Manual order' }}</span>
                <div class="report-bar-track"><div class="report-bar channel-bar" :style="{ width: reportBarWidth(channel.sessions, maxChannelSessions) }"></div></div>
                <strong>{{ channel.sessions }}</strong>
              </div>
            </div>
            <p v-else class="report-empty">No order method activity recorded in this period.</p>
          </section>

          <section class="report-card">
            <h5>Repeat customers</h5>
            <p class="report-help">Customers with more than one bill in this date range.</p>
            <table v-if="salesReport.repeat_customers.length" class="styled-table repeat-customer-table">
              <thead><tr><th>Customer</th><th>Bills</th><th>Sales</th></tr></thead>
              <tbody>
                <tr v-for="customer in salesReport.repeat_customers" :key="customer.customer_id">
                  <td>{{ customer.name }}<small>{{ customer.customer_id }}</small></td>
                  <td>{{ customer.order_count }}</td>
                  <td>₹{{ Number(customer.total_spent).toLocaleString('en-IN', { maximumFractionDigits: 2 }) }}</td>
                </tr>
              </tbody>
            </table>
            <p v-else class="report-empty">No repeat customers in this date range yet.</p>
          </section>
        </div>
      </template>
      </details>
    </div>

    </template>
  </div>
</template>

<script>
import SupplierBillPanel from './SupplierBillPanel.vue'
import OwnerSalesDashboard from './OwnerSalesDashboard.vue'
import { apiFetch } from '../api.js'

// Report filters start with a useful date range so the dashboard is ready on entry.
function todayDate() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
}

function thisMonthStart() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-01`;
}

export default {
  name: 'AdminDashboard',
  components: { SupplierBillPanel, OwnerSalesDashboard },
  props: { active: { type: Boolean, default: true } },
  watch: {
    // Password is required every time the admin tab is entered; drafts in the forms are kept in memory.
    active(isActive) {
      if (!isActive) this.lockAccess();
    }
  },
  // This state holds the admin session, editable inventory/customer forms, and report data.
  data() {
    return {
      activeTab: 'stock',
      stock: [],
      audit: [],
      salesReport: null,
      reportLoading: false,
      reportError: '',
      appliedReportDates: null,
      reportRevision: 0,
      reportStartDate: thisMonthStart(),
      reportEndDate: todayDate(),
      funnelStages: [
        { key: 'started', label: 'Order started', color: 'sales-bar' },
        { key: 'added_item', label: 'Added an item', color: 'requested-bar' },
        { key: 'checkout_started', label: 'Reached billing', color: 'channel-bar' },
        { key: 'completed', label: 'Bill completed', color: 'purchased-bar' },
        { key: 'abandoned', label: 'Not completed (30m idle)', color: 'removed-bar' }
      ],
      newItem: { item: '', quantity: 0, price: 0, gst_percentage: 18.0 },
      custForm: { id: '', name: '', email: '', gst_number: '', address: '', address2: '' },
      accessGranted: false,
      accessRequestId: 0,
      entryRole: 'admin',
      entryPassword: '',
      entryError: null,
      sessionToken: '',
      sessionExpiryTimer: null,
    }
  },
  mounted() {
    this.accessGranted = false;
  },
  beforeUnmount() {
    this.lockAccess();
  },
  // Chart maxima keep related bars comparable within each report section.
  computed: {
    maxDailyRevenue() {
      return Math.max(0, ...((this.salesReport && this.salesReport.daily_sales) || []).map(row => Number(row.revenue) || 0));
    },
    maxItemInterest() {
      return Math.max(0, ...((this.salesReport && this.salesReport.top_items) || []).flatMap(item => [
        Number(item.searched_sessions) || 0,
        Number(item.requested_quantity) || 0,
        Number(item.purchased_quantity) || 0
      ]));
    },
    maxRemovedQuantity() {
      return Math.max(0, ...((this.salesReport && this.salesReport.removed_items) || []).map(item => Number(item.quantity) || 0));
    },
    maxUnfulfilledCount() {
      return Math.max(0, ...((this.salesReport && this.salesReport.unfulfilled_items) || []).flatMap(item => [
        Number(item.unavailable_count) || 0,
        Number(item.unmatched_count) || 0,
        Number(item.skipped_count) || 0
      ]));
    },
    maxChannelSessions() {
      return Math.max(0, ...((this.salesReport && this.salesReport.channels) || []).map(item => Number(item.sessions) || 0));
    }
  },
  methods: {
    // Locking clears credentials but preserves in-progress form drafts.
    lockAccess() {
      this.accessRequestId++;
      if (this.sessionExpiryTimer) clearTimeout(this.sessionExpiryTimer);
      this.sessionExpiryTimer = null;
      this.accessGranted = false;
      this.entryPassword = '';
      this.entryError = null;
      this.sessionToken = '';
    },
    closeAccess() {
      this.lockAccess();
      this.$emit('close');
    },
    async verifyEntryAccess() {
      if (!this.entryPassword) {
        this.entryError = "Password is required.";
        return;
      }
      this.entryError = null;
      const requestId = this.accessRequestId;
      try {
        const res = await apiFetch('/api/admin/auth/verify', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ role: this.entryRole, password: this.entryPassword })
        });
        const data = await res.json();
        if (requestId !== this.accessRequestId) return;
        if (!res.ok) throw new Error(data.detail || "Access denied.");
        if (!data.access_token || !Number.isInteger(data.expires_in)) {
          throw new Error("The server returned an invalid admin session.");
        }
        this.accessGranted = true;
        this.sessionToken = data.access_token;
        this.entryPassword = '';
        this.sessionExpiryTimer = setTimeout(() => this.lockAccess(), data.expires_in * 1000);
        this.loadAdminData();
      } catch (err) {
        if (requestId !== this.accessRequestId) return;
        this.entryError = err.message;
      }
    },
    async loadAdminData() {
      try {
        const adminHeaders = {
          Authorization: `Bearer ${this.sessionToken}`
        };
        const resS = await apiFetch('/api/admin/stock', { headers: adminHeaders });
        if (resS.ok) this.stock = await resS.json();

        const resA = await apiFetch('/api/admin/audit-logs', { headers: adminHeaders });
        if (resA.ok) this.audit = await resA.json();
      } catch (err) {
        console.error("Failed to load admin data:", err);
      }
    },
    // Report helpers validate the range and prepare the dashboard's chart inputs.
    openSalesReport() {
      this.activeTab = 'reports';
      this.loadSalesReport();
    },
    reportBarWidth(value, maximum) {
      if (!maximum || maximum <= 0) return '0%';
      return `${Math.max(0, Math.min(100, Number(value || 0) / maximum * 100))}%`;
    },
    requestDelete(item) {
      if (window.confirm(`Delete "${item.item}" and remove its current quantity from godown stock?`)) {
        this.executeStockAction('delete', item);
      }
    },
    formatReportDate(value) {
      return new Date(`${value}T00:00:00`).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
    },
    async loadSalesReport() {
      if (!this.reportStartDate || !this.reportEndDate || this.reportStartDate > this.reportEndDate) {
        this.reportError = 'Choose a valid date range.';
        return;
      }
      this.reportRevision += 1;
      this.appliedReportDates = {
        from: this.reportStartDate,
        to: this.reportEndDate,
        key: this.reportRevision
      };
      this.reportLoading = true;
      this.reportError = '';
      this.salesReport = null;
      try {
        const params = new URLSearchParams({
          from_date: this.reportStartDate,
          to_date: this.reportEndDate
        });
        const res = await apiFetch(`/api/admin/reports/sales?${params.toString()}`, {
          headers: this.adminAuthHeaders()
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Unable to load sales report.');
        this.salesReport = data;
      } catch (err) {
        this.reportError = err.message || 'Unable to load sales report.';
      } finally {
        this.reportLoading = false;
      }
    },
    adminAuthHeaders() {
      return { Authorization: `Bearer ${this.sessionToken}` };
    },
    async executeStockAction(actionType, selectedItem = null) {
      try {
        let res;
        if (actionType === 'add') {
          if (!this.newItem.item) throw new Error("Item name cannot be empty.");
          res = await apiFetch('/api/admin/stock/add', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', ...this.adminAuthHeaders() },
            body: JSON.stringify({
              item: this.newItem.item,
              quantity: this.newItem.quantity,
              price: this.newItem.price,
              gst_percentage: this.newItem.gst_percentage
            })
          });
        } else if (actionType === 'update') {
          res = await apiFetch('/api/admin/stock/update', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json', ...this.adminAuthHeaders() },
            body: JSON.stringify({
              item_id: selectedItem.id,
              quantity: selectedItem.quantity,
              price: selectedItem.price,
              gst_percentage: selectedItem.gst_percentage
            })
          });
        } else if (actionType === 'delete') {
          res = await apiFetch('/api/admin/stock/delete', {
            method: 'DELETE',
            headers: { 'Content-Type': 'application/json', ...this.adminAuthHeaders() },
            body: JSON.stringify({
              item_id: selectedItem.id
            })
          });
        } else {
          throw new Error("Unsupported admin stock action.");
        }
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to process stock action.");
        alert(data.message);
        if (actionType === 'add') {
          this.newItem = { item: '', quantity: 0, price: 0, gst_percentage: 18.0 };
        }
        this.loadAdminData();
      } catch (err) {
        alert(err.message);
      }
    },
    // Save customer records through authenticated routes and reset only after success.
    async registerCustomer() {
      if (!this.custForm.id || !this.custForm.name || !this.custForm.email) {
        alert("ID, Name, and Email are required fields.");
        return;
      }

      try {
        const res = await apiFetch('/api/admin/customer/register', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            ...this.adminAuthHeaders()
          },
          body: JSON.stringify({
            ...this.custForm,
          })
        });

        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Customer registration failed.");

        alert(`Customer ${this.custForm.id} registered successfully!`);
        this.custForm = { id: '', name: '', email: '', gst_number: '', address: '', address2: '' };
      } catch (err) {
        alert(err.message);
      }
    }
  }
}
</script>

<style scoped>
/* Tab navigation, forms, and shared admin content containers. */
.tab-bar { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 20px; border-bottom: 1px solid rgba(255,255,255,0.1); padding-bottom: 12px; }
.tab-bar button { background: transparent; color: #94a3b8; border: 1px solid rgba(255,255,255,0.1); padding: 10px 18px; border-radius: 8px; cursor: pointer; font-weight: 600; transition: all 0.2s; }
.tab-bar button.active { background: #2563eb; color: #fff; border-color: #3b82f6; box-shadow: 0 4px 12px rgba(37,99,235,0.2); }

.admin-section { background: rgba(15, 23, 42, 0.4); padding: 20px; border-radius: 12px; border: 1px solid rgba(255,255,255,0.05); }
.section-desc { font-size: 0.85rem; color: #94a3b8; margin-bottom: 16px; }

.grid-form { display: grid; grid-template-columns: repeat(2, 1fr); gap: 16px; margin-bottom: 20px; }
.form-group { display: flex; flex-direction: column; gap: 6px; }
.form-group.full-width { grid-column: span 2; }
.form-group label { font-size: 0.85rem; color: #cbd5e1; font-weight: 500; }
.form-group input, .form-group textarea { padding: 10px; background: #1e293b; border: 1px solid rgba(255,255,255,0.1); border-radius: 6px; color: #fff; }
.form-group textarea { min-height: 80px; resize: vertical; }

/* Inventory and audit tables use compact controls to fit dense records. */
.styled-table { width: 100%; border-collapse: collapse; margin-top: 10px; }
.styled-table th, .styled-table td { padding: 12px; border-bottom: 1px solid rgba(255,255,255,0.1); text-align: left; }
.styled-table th { color: #94a3b8; font-size: 0.85rem; font-weight: 600; }
.inline-input { width: 90px; padding: 6px; background: #0f172a; border: 1px solid rgba(255,255,255,0.2); color: #fff; border-radius: 4px; }

.badge { background: #3b82f6; padding: 4px 8px; border-radius: 4px; font-size: 0.75rem; color: #fff; }
.badge.pending { background: #d97706; margin-left: 6px; }

.btn-primary { background: #2563eb; color: #fff; padding: 10px 20px; border: none; border-radius: 8px; cursor: pointer; font-weight: 600; }
.btn-success { background: #16a34a; color: #fff; padding: 6px 12px; border: none; border-radius: 6px; cursor: pointer; font-weight: 500; }
.btn-danger { background: #dc2626; color: #fff; padding: 8px 14px; border: none; border-radius: 6px; cursor: pointer; font-weight: 500; }
.styled-table .btn-danger { margin-left: 8px; }

/* Authentication modal and the date-filtered sales report visualizations. */
.modal-overlay { position: fixed; top: 0; left: 0; width: 100vw; height: 100vh; background: rgba(0,0,0,0.75); backdrop-filter: blur(4px); display: flex; align-items: center; justify-content: center; z-index: 999; }
.modal-card { position: relative; background: #1e293b; padding: 24px; border-radius: 12px; border: 1px solid rgba(255,255,255,0.1); width: 400px; box-shadow: 0 10px 25px rgba(0,0,0,0.5); }
.modal-close { position: absolute; top: 14px; right: 14px; display: grid; place-items: center; width: 36px; height: 36px; border: 1px solid #e6deef; border-radius: 10px; background: #f7f4fb; color: #594f6b; font-size: 23px; line-height: 1; cursor: pointer; }
.modal-close:hover { background: #eee8f8; color: #392b59; }
.modal-card h4 { padding-right: 35px; }
.modal-card h4 { margin-bottom: 8px; font-size: 1.1rem; }
.modal-card p { font-size: 0.85rem; color: #94a3b8; }
.modal-input { width: 100%; padding: 10px; margin: 16px 0; background: #0f172a; border: 1px solid rgba(255,255,255,0.2); border-radius: 6px; color: #fff; }
.modal-actions { display: flex; gap: 10px; justify-content: flex-end; }
.error-text { color: #ef4444; font-size: 0.85rem; margin-top: 12px; }
.report-heading { display: flex; justify-content: space-between; align-items: flex-start; gap: 20px; margin-bottom: 20px; }
.report-heading h4 { font-size: 1.15rem; margin-bottom: 6px; }
.report-filters { display: flex; align-items: flex-end; gap: 10px; flex-wrap: wrap; }
.report-filters label { display: grid; gap: 5px; color: #cbd5e1; font-size: 0.8rem; }
.report-filters input { padding: 8px; background: #0f172a; border: 1px solid rgba(255,255,255,0.2); border-radius: 6px; color: #fff; }
.report-filters button:disabled { opacity: 0.65; cursor: wait; }
.report-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-bottom: 18px; }
.report-kpi, .report-card { background: rgba(30, 41, 59, 0.72); border: 1px solid rgba(255,255,255,0.08); border-radius: 10px; }
.report-kpi { display: grid; gap: 8px; padding: 16px; }
.report-kpi span, .report-help { color: #94a3b8; font-size: 0.82rem; }
.report-kpi strong { font-size: 1.25rem; }
.report-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.report-card { padding: 18px; min-width: 0; }
.report-card h5 { font-size: 1rem; margin-bottom: 5px; }
.report-help { margin-bottom: 14px; line-height: 1.5; }
.report-bars { display: grid; gap: 10px; }
.report-bar-row { display: grid; grid-template-columns: minmax(90px, 1fr) minmax(90px, 2fr) auto; align-items: center; gap: 10px; font-size: 0.82rem; }
.report-bar-label { overflow-wrap: anywhere; color: #cbd5e1; }
.report-bar-track { height: 10px; overflow: hidden; background: #0f172a; border-radius: 99px; }
.report-bar { height: 100%; min-width: 0; border-radius: inherit; transition: width 0.25s ease; }
.sales-bar { background: #3b82f6; }
.requested-bar { background: #f59e0b; }
.purchased-bar { background: #22c55e; }
.searched-bar { background: #38bdf8; }
.removed-bar { background: #ef4444; }
.unavailable-bar { background: #fb7185; }
.unmatched-bar { background: #c084fc; }
.skipped-bar { background: #64748b; }
.channel-bar { background: #a78bfa; }
.interest-row { display: grid; gap: 7px; padding-bottom: 8px; border-bottom: 1px solid rgba(255,255,255,0.06); }
.interest-name { overflow-wrap: anywhere; }
.interest-value { display: grid; grid-template-columns: 105px 1fr; gap: 8px; align-items: center; color: #cbd5e1; font-size: 0.78rem; }
.unfulfilled-value { grid-template-columns: 90px minmax(0, 1fr) 24px; }
.report-legend { display: flex; gap: 16px; margin-top: 12px; color: #cbd5e1; font-size: 0.78rem; }
.report-legend span { display: inline-flex; gap: 6px; align-items: center; }
.report-legend i { width: 9px; height: 9px; border-radius: 50%; }
.legend-requested { background: #f59e0b; }
.legend-purchased { background: #22c55e; }
.legend-searched { background: #38bdf8; }
.report-empty { color: #94a3b8; font-size: 0.85rem; padding: 12px 0; }
.report-error { color: #fca5a5; margin-bottom: 12px; }
.additional-insights > summary { cursor: pointer; color: #93c5fd; margin: 20px 0; text-align: left; }
.repeat-customer-table { font-size: 0.82rem; }
.repeat-customer-table td small { display: block; color: #94a3b8; margin-top: 3px; }
@media (max-width: 900px) {
  .report-heading { flex-direction: column; }
  .report-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 640px) {
  .report-grid { grid-template-columns: 1fr; }
  .report-bar-row { grid-template-columns: minmax(80px, 1fr) minmax(70px, 1.5fr) auto; }
  .report-filters { align-items: stretch; width: 100%; }
  .report-filters label { flex: 1; }
}
</style>

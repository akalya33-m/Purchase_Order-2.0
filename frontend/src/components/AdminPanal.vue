<template>
  <div class="card-glass">
    <div v-if="!accessGranted" class="modal-overlay">
      <div class="modal-card">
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
      <button :class="{ active: activeTab === 'customer' }" @click="activeTab = 'customer'">
        👤 Register/Manage Customer
      </button>
      <button :class="{ active: activeTab === 'audit' }" @click="activeTab = 'audit'">
        📋 Audit History Logs
      </button>
    </div>

    <!-- TAB 1: STOCK INVENTORY & GST EDITING -->
    <div v-if="activeTab === 'stock'" class="admin-section">
      <h4>Godown Stock Catalog</h4>
      <p class="section-desc">Modify quantities, unit prices, or GST percentages directly. Click "Save Changes" to authorize with password.</p>
      
      <table class="styled-table">
        <thead>
          <tr>
            <th>ID</th>
            <th>Item Name</th>
            <th>Stock Qty</th>
            <th>Price (₹)</th>
            <th>GST %</th>
            <th>Update</th>
            <th>Delete</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="s in stock" :key="s.id">
            <td>{{ s.id }}</td>
            <td><strong>{{ s.item }}</strong></td>
            <td><input type="number" v-model.number="s.quantity" class="inline-input" min="0" /></td>
            <td><input type="number" step="0.01" v-model.number="s.price" class="inline-input" min="0" /></td>
            <td><input type="number" step="0.01" v-model.number="s.gst_percentage" class="inline-input" min="0" />%</td>
            <td>
              <button class="btn-success" @click="executeStockAction('update', s)">Save Changes</button>
            </td>
            <td>
              <button class="btn-danger" @click="executeStockAction('delete', s)">Delete Item</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- TAB 2: ADD NEW ITEM TO CATALOG (UNLIMITED) -->
    <div v-if="activeTab === 'add'" class="admin-section">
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

    <!-- TAB 3: REGISTER / COMPLETE CUSTOMER PROFILE -->
    <div v-if="activeTab === 'customer'" class="admin-section">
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
    <div v-if="activeTab === 'audit'" class="admin-section">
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

    </template>
  </div>
</template>

<script>
export default {
  name: 'AdminDashboard',
  props: { active: { type: Boolean, default: true } },
  watch: {
    // Password is required every time the admin tab is entered; drafts in the forms are kept in memory.
    active(isActive) {
      if (!isActive) this.lockAccess();
    }
  },
  data() {
    return {
      activeTab: 'stock',
      stock: [],
      audit: [],
      newItem: { item: '', quantity: 0, price: 0, gst_percentage: 18.0 },
      custForm: { id: '', name: '', email: '', gst_number: '', address: '', address2: '' },
      accessGranted: false,
      entryRole: 'admin',
      entryPassword: '',
      entryError: null,
      sessionRole: 'admin',
      sessionPassword: '',
    }
  },
  mounted() {
    this.accessGranted = false;
  },
  methods: {
    lockAccess() {
      this.accessGranted = false;
      this.entryPassword = '';
      this.entryError = null;
      this.sessionPassword = '';
    },
    async verifyEntryAccess() {
      if (!this.entryPassword) {
        this.entryError = "Password is required.";
        return;
      }
      this.entryError = null;
      try {
        const res = await fetch('/api/admin/auth/verify', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ role: this.entryRole, password: this.entryPassword })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Access denied.");
        this.accessGranted = true;
        this.sessionRole = this.entryRole;
        this.sessionPassword = this.entryPassword;
        this.loadAdminData();
      } catch (err) {
        this.entryError = err.message;
      }
    },
    async loadAdminData() {
      try {
        const resS = await fetch('/api/admin/stock');
        if (resS.ok) this.stock = await resS.json();

        const resA = await fetch('/api/admin/audit-logs');
        if (resA.ok) this.audit = await resA.json();
      } catch (err) {
        console.error("Failed to load admin data:", err);
      }
    },
    async executeStockAction(actionType, selectedItem = null) {
      try {
        let res;
        if (actionType === 'add') {
          if (!this.newItem.item) throw new Error("Item name cannot be empty.");
          res = await fetch('/api/admin/stock/add', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              password: this.sessionPassword,
              role: this.sessionRole,
              item: this.newItem.item,
              quantity: this.newItem.quantity,
              price: this.newItem.price,
              gst_percentage: this.newItem.gst_percentage
            })
          });
        } else if (actionType === 'update') {
          res = await fetch('/api/admin/stock/update', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              password: this.sessionPassword,
              role: this.sessionRole,
              item_id: selectedItem.id,
              quantity: selectedItem.quantity,
              price: selectedItem.price,
              gst_percentage: selectedItem.gst_percentage
            })
          });
        } else if (actionType === 'delete') {
          res = await fetch('/api/admin/stock/delete', {
            method: 'DELETE',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              password: this.sessionPassword,
              role: this.sessionRole,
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
    async registerCustomer() {
      if (!this.custForm.id || !this.custForm.name || !this.custForm.email) {
        alert("ID, Name, and Email are required fields.");
        return;
      }

      try {
        const res = await fetch('/api/admin/customer/register', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(this.custForm)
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
.tab-bar { display: flex; gap: 10px; margin-bottom: 20px; border-bottom: 1px solid rgba(255,255,255,0.1); padding-bottom: 12px; }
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

.styled-table { width: 100%; border-collapse: collapse; margin-top: 10px; }
.styled-table th, .styled-table td { padding: 12px; border-bottom: 1px solid rgba(255,255,255,0.1); text-align: left; }
.styled-table th { color: #94a3b8; font-size: 0.85rem; font-weight: 600; }
.inline-input { width: 90px; padding: 6px; background: #0f172a; border: 1px solid rgba(255,255,255,0.2); color: #fff; border-radius: 4px; }

.badge { background: #3b82f6; padding: 4px 8px; border-radius: 4px; font-size: 0.75rem; color: #fff; }

.btn-primary { background: #2563eb; color: #fff; padding: 10px 20px; border: none; border-radius: 8px; cursor: pointer; font-weight: 600; }
.btn-success { background: #16a34a; color: #fff; padding: 6px 12px; border: none; border-radius: 6px; cursor: pointer; font-weight: 500; }
.btn-danger { background: #dc2626; color: #fff; padding: 8px 14px; border: none; border-radius: 6px; cursor: pointer; font-weight: 500; }

/* Authentication Modal */
.modal-overlay { position: fixed; top: 0; left: 0; width: 100vw; height: 100vh; background: rgba(0,0,0,0.75); backdrop-filter: blur(4px); display: flex; align-items: center; justify-content: center; z-index: 999; }
.modal-card { background: #1e293b; padding: 24px; border-radius: 12px; border: 1px solid rgba(255,255,255,0.1); width: 400px; box-shadow: 0 10px 25px rgba(0,0,0,0.5); }
.modal-card h4 { margin-bottom: 8px; font-size: 1.1rem; }
.modal-card p { font-size: 0.85rem; color: #94a3b8; }
.modal-input { width: 100%; padding: 10px; margin: 16px 0; background: #0f172a; border: 1px solid rgba(255,255,255,0.2); border-radius: 6px; color: #fff; }
.modal-actions { display: flex; gap: 10px; justify-content: flex-end; }
.error-text { color: #ef4444; font-size: 0.85rem; margin-top: 12px; }
</style>
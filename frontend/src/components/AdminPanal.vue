<template>
  <div class="card-glass">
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
    <div v-show="activeTab === 'stock'" class="admin-section">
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
            <th>Action</th>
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
              <button class="btn-success" @click="openPasswordModal('update', s)">Save Changes</button>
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
      <button class="btn-primary" @click="openPasswordModal('add')">Add Item to Inventory</button>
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

    <!-- ADMIN PASSWORD AUTHENTICATION MODAL -->
    <div v-if="showPasswordModal" class="modal-overlay">
      <div class="modal-card">
        <h4>🔐 {{ actionType === 'delete' ? 'Delete Inventory Item' : 'Admin Security Authorization' }}</h4>
        <p v-if="actionType === 'delete'">
          Deleting <strong>{{ selectedItem.item }}</strong> removes it and its remaining quantity from the godown stock catalog.
          Enter your administrative password to continue.
        </p>
        <p v-else>Enter your administrative password to execute this operation:</p>
        <input 
          type="password" 
          v-model="adminPassword" 
          placeholder="Enter Admin Password" 
          class="modal-input" 
          @keyup.enter="confirmAction"
        />
        
        <div class="modal-actions">
          <button :class="actionType === 'delete' ? 'btn-danger' : 'btn-primary'" @click="confirmAction">
            {{ actionType === 'delete' ? 'Confirm Delete' : 'Confirm & Apply' }}
          </button>
          <button class="btn-danger" @click="closeModal">Cancel</button>
        </div>
        <p v-if="authError" class="error-text">{{ authError }}</p>
      </div>
    </div>
  </div>
</template>

<script>
export default {
  name: 'AdminDashboard',
  data() {
    return {
      activeTab: 'stock',
      stock: [],
      audit: [],
      newItem: { item: '', quantity: 0, price: 0, gst_percentage: 18.0 },
      custForm: { id: '', name: '', email: '', gst_number: '', address: '', address2: '' },
      showPasswordModal: false,
      adminPassword: '',
      actionType: null, // 'add', 'update', or 'delete'
      selectedItem: null,
      authError: null
    }
  },
  mounted() {
    this.loadAdminData();
  },
  methods: {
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
    openPasswordModal(type, item = null) {
      this.actionType = type;
      this.selectedItem = item;
      this.adminPassword = '';
      this.authError = null;
      this.showPasswordModal = true;
    },
    requestDelete(item) {
      if (window.confirm(`Delete "${item.item}" and remove its current quantity from godown stock?`)) {
        this.openPasswordModal('delete', item);
      }
    },
    closeModal() {
      this.showPasswordModal = false;
      this.adminPassword = '';
      this.authError = null;
    },
    async confirmAction() {
      if (!this.adminPassword) {
        this.authError = "Admin password is required.";
        return;
      }

      try {
        if (this.actionType === 'add') {
          if (!this.newItem.item) throw new Error("Item name cannot be empty.");

          const res = await fetch('/api/admin/stock/add', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              password: this.adminPassword,
              item: this.newItem.item,
              quantity: this.newItem.quantity,
              price: this.newItem.price,
              gst_percentage: this.newItem.gst_percentage
            })
          });

          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || "Failed to add new item.");

          alert(data.message);
          this.newItem = { item: '', quantity: 0, price: 0, gst_percentage: 18.0 };
        } 
        else if (this.actionType === 'update') {
          const res = await fetch('/api/admin/stock/update', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              password: this.adminPassword,
              item_id: this.selectedItem.id,
              quantity: this.selectedItem.quantity,
              price: this.selectedItem.price,
              gst_percentage: this.selectedItem.gst_percentage
            })
          });

          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || "Failed to update item.");

          alert(data.message);
        }
        else if (this.actionType === 'delete') {
          const res = await fetch('/api/admin/stock/delete', {
            method: 'DELETE',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              password: this.adminPassword,
              item_id: this.selectedItem.id
            })
          });

          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || "Failed to delete item.");

          alert(data.message);
        }

        this.closeModal();
        this.loadAdminData();
      } catch (err) {
        this.authError = err.message;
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
.styled-table .btn-danger { margin-left: 8px; }

/* Authentication Modal */
.modal-overlay { position: fixed; top: 0; left: 0; width: 100vw; height: 100vh; background: rgba(0,0,0,0.75); backdrop-filter: blur(4px); display: flex; align-items: center; justify-content: center; z-index: 999; }
.modal-card { background: #1e293b; padding: 24px; border-radius: 12px; border: 1px solid rgba(255,255,255,0.1); width: 400px; box-shadow: 0 10px 25px rgba(0,0,0,0.5); }
.modal-card h4 { margin-bottom: 8px; font-size: 1.1rem; }
.modal-card p { font-size: 0.85rem; color: #94a3b8; }
.modal-input { width: 100%; padding: 10px; margin: 16px 0; background: #0f172a; border: 1px solid rgba(255,255,255,0.2); border-radius: 6px; color: #fff; }
.modal-actions { display: flex; gap: 10px; justify-content: flex-end; }
.error-text { color: #ef4444; font-size: 0.85rem; margin-top: 12px; }
</style>s
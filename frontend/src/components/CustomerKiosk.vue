<template>
  <div class="card-glass">
    <!-- Step 1: Customer Identity Selection -->
    <div v-if="step === 1" class="step-container">
      <h3>Step 1: Select Customer Status</h3>

      <div class="toggle-group">
        <button 
          :class="{ active: customerType === 'existing' }" 
          @click="customerType = 'existing'">
          Existing Customer
        </button>
        <button 
          :class="{ active: customerType === 'new' }" 
          @click="customerType = 'new'">
          New Customer
        </button>
      </div>

      <!-- EXISTING CUSTOMER FORM -->
      <div v-if="customerType === 'existing'" class="form-section">
        <label>Enter Your Customer ID:</label>
        <div class="form-row">
          <input v-model="existingId" placeholder="e.g. CUST-1001" />
          <button class="btn-primary" @click="handleVerifyExisting">Verify & Proceed</button>
        </div>
      </div>

      <!-- NEW CUSTOMER FORM -->
      <div v-if="customerType === 'new'" class="form-section">
        <h4>Register New Profile</h4>
        <div class="grid-form">
          <input v-model="newCust.name" placeholder="Full Name *" />
          <input v-model="newCust.email" placeholder="Email Address (for receipts) *" />
          <input v-model="newCust.gst_number" placeholder="Govt GST Number (Optional for B2B)" />
          <textarea v-model="newCust.address" placeholder="Billing Address"></textarea>
        </div>
        <button class="btn-success" @click="handleRegisterNew">Register & Get Customer ID</button>
      </div>

      <p v-if="error" class="error-banner">{{ error }}</p>
    </div>

    <!-- Step 2: Image OCR Scan & Resolution -->
    <div v-if="step === 2" class="step-container">
      <div class="header-banner">
        <h3>Step 2: Upload Order Slip</h3>
        <span class="badge">Customer: {{ verifiedCustomer.name }} ({{ verifiedCustomer.id }})</span>
      </div>

      <div class="upload-zone">
        <input type="file" @change="onFileSelected" accept="image/*" />
        <button :disabled="!selectedFile || loading" class="btn-success" @click="scanSlip">
          {{ loading ? 'Running OCR Scan...' : 'Extract Slip Items' }}
        </button>
      </div>

      <!-- Human in the Loop Resolution Section -->
      <div v-if="unresolvedItems.length > 0" class="resolution-section">
        <h4>⚠️ Action Required: Resolve Unmatched / Out-of-Stock Items</h4>
        <div v-for="(item, idx) in unresolvedItems" :key="idx" class="resolution-card">
          <p><strong>Extracted Item:</strong> "{{ item.extracted_name }}" (Requested: {{ item.requested_qty }})</p>
          <p class="reason-text">Reason: {{ item.reason }}</p>

          <div class="resolution-actions">
            <select v-model="item.selectedReplacement">
              <option disabled value="">Choose replacement from Godown</option>
              <option v-for="g in godownCatalog" :key="g.item" :value="g">
                {{ g.item }} (Available: {{ g.quantity }} | ₹{{ g.price }})
              </option>
            </select>
            <button class="btn-primary" :disabled="!item.selectedReplacement" @click="applyReplacement(item, idx)">Replace Item</button>
            <button class="btn-warning" @click="skipItem(idx)">Skip Item</button>
          </div>
        </div>
      </div>
    </div>

    <!-- Step 3: Interactive Pre-Billing Cart -->
    <div v-if="step === 3" class="step-container">
      <h3>Step 3: Pre-Billing Review & Stock Synchronization</h3>
      <table class="styled-table">
        <thead>
          <tr>
            <th>Item Name</th>
            <th>Quantity</th>
            <th>Unit Price</th>
            <th>GST %</th>
            <th>Total (₹)</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, idx) in cart" :key="idx">
            <td>{{ row.item_name }}</td>
            <td>
              <input type="number" min="1" v-model.number="row.quantity" @change="onQuantityChange(row)" />
            </td>
            <td>₹{{ row.unit_price }}</td>
            <td>{{ row.gst_percentage }}%</td>
            <td>₹{{ calculateLineTotal(row) }}</td>
            <td><button class="btn-danger" @click="removeFromCart(idx)">Remove</button></td>
          </tr>
        </tbody>
      </table>

      <div class="total-bar">
        <h3>Grand Total: ₹{{ grandTotal.toFixed(2) }}</h3>
        <button class="btn-success" :disabled="loading" @click="finalizeInvoice">
          {{ loading ? 'Finalizing...' : 'Generate Bill & Send Receipt' }}
        </button>
      </div>
    </div>
  </div>
</template>

<script>
export default {
  name: 'CustomerKiosk',
  data() {
    return {
      step: 1,
      customerType: 'existing',
      existingId: '',
      newCust: { name: '', email: '', gst_number: '', address: '' },
      verifiedCustomer: null,
      error: null,
      selectedFile: null,
      loading: false,
      cart: [],
      unresolvedItems: [],
      godownCatalog: [],
      editLogs: []
    }
  },
  computed: {
    grandTotal() {
      return this.cart.reduce((sum, r) => sum + (r.quantity * r.unit_price * (1 + r.gst_percentage / 100)), 0);
    }
  },
  methods: {
    async handleVerifyExisting() {
      if (!this.existingId) return this.error = "Please enter your Customer ID.";
      this.existingId = this.existingId.trim().toUpperCase();
      this.error = null;

      try {
        const res = await fetch('/api/customer/verify-or-register', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ is_new: false, customer_id: this.existingId })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Verification failed");

        this.verifiedCustomer = data.customer;
        this.step = 2;
      } catch (err) {
        this.error = err.message;
      }
    },
    async handleRegisterNew() {
      if (!this.newCust.name || !this.newCust.email) {
        return this.error = "Name and Email are required.";
      }
      this.error = null;

      try {
        const res = await fetch('/api/customer/verify-or-register', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ is_new: true, ...this.newCust })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Registration failed");

        alert(`Registration successful! Your Customer ID is: ${data.customer.id}`);
        this.verifiedCustomer = data.customer;
        this.step = 2;
      } catch (err) {
        this.error = err.message;
      }
    },
    onFileSelected(e) { this.selectedFile = e.target.files[0]; },
    async scanSlip() {
      this.loading = true;
      const formData = new FormData();
      formData.append('file', this.selectedFile);

      const res = await fetch('/api/ocr/scan', { method: 'POST', body: formData });
      const data = await res.json();
      
      this.godownCatalog = data.available_godown_catalog;
      this.cart = data.extracted_items
        .filter(i => i.status === 'MATCHED')
        .map(i => ({
          item_name: i.godown_item,
          quantity: i.requested_qty,
          unit_price: i.unit_price,
          gst_percentage: i.gst_percentage,
          original_qty: i.requested_qty
        }));
      
      this.unresolvedItems = data.extracted_items.filter(i => i.status === 'UNRESOLVED');
      this.loading = false;
      if (this.unresolvedItems.length === 0) this.step = 3;
    },
    applyReplacement(item, idx) {
      const g = item.selectedReplacement;
      this.cart.push({
        item_name: g.item,
        quantity: Math.min(item.requested_qty, g.quantity),
        unit_price: parseFloat(g.price),
        gst_percentage: parseFloat(g.gst_percentage),
        original_qty: item.requested_qty
      });
      this.unresolvedItems.splice(idx, 1);
      if (this.unresolvedItems.length === 0) this.step = 3;
    },
    skipItem(idx) {
      this.unresolvedItems.splice(idx, 1);
      if (this.unresolvedItems.length === 0) this.step = 3;
    },
    onQuantityChange(row) {
      this.editLogs.push({
        edit_stage: 'PRE_BILLING',
        item_name: row.item_name,
        old_quantity: row.original_qty,
        new_quantity: row.quantity
      });
      row.original_qty = row.quantity;
    },
    calculateLineTotal(row) {
      return (row.quantity * row.unit_price * (1 + row.gst_percentage / 100)).toFixed(2);
    },
    removeFromCart(idx) { this.cart.splice(idx, 1); },
    async finalizeInvoice() {
      this.loading = true;
      const payload = {
        customer_id: this.verifiedCustomer.id,
        items: this.cart,
        edit_logs: this.editLogs
      };

      const res = await fetch('/api/order/finalize', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      this.loading = false;
      if (res.ok) {
        alert(`Invoice #${data.bill_number} generated successfully! Receipt sent via Email.`);
        this.step = 1;
        this.cart = [];
      }
    }
  }
}
</script>

<style scoped>
.toggle-group { display: flex; gap: 12px; margin: 20px 0; }
.toggle-group button { flex: 1; padding: 12px; border: 1px solid rgba(255,255,255,0.2); background: rgba(15,23,42,0.6); color: #94a3b8; border-radius: 8px; font-weight: 600; cursor: pointer; }
.toggle-group button.active { background: #2563eb; color: #fff; border-color: #3b82f6; }
.grid-form { display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px; margin: 15px 0; }
.grid-form input, .grid-form textarea { padding: 10px; background: #1e293b; border: 1px solid rgba(255,255,255,0.1); border-radius: 6px; color: #fff; }
.form-row { display: flex; gap: 12px; margin-top: 10px; }
.form-row input { flex: 1; padding: 12px; border-radius: 8px; border: 1px solid rgba(255,255,255,0.2); background: #1e293b; color: #fff; }
.error-banner { margin-top: 15px; color: #ef4444; font-weight: 500; }
.btn-primary { background: #2563eb; color: #fff; padding: 10px 20px; border-radius: 8px; border: none; cursor: pointer; }
.btn-success { background: #16a34a; color: #fff; padding: 10px 20px; border-radius: 8px; border: none; cursor: pointer; }
.btn-warning { background: #d97706; color: #fff; padding: 8px 14px; border-radius: 6px; border: none; cursor: pointer; }
.btn-danger { background: #dc2626; color: #fff; padding: 6px 12px; border-radius: 6px; border: none; cursor: pointer; }
.resolution-section { margin-top: 24px; background: rgba(220, 38, 38, 0.1); border: 1px solid rgba(220, 38, 38, 0.3); padding: 16px; border-radius: 12px; }
.resolution-card { background: #1e293b; padding: 12px; border-radius: 8px; margin-top: 10px; }
.resolution-actions { display: flex; gap: 10px; margin-top: 10px; }
.resolution-actions select { flex: 1; background: #0f172a; color: #fff; padding: 8px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.2); }
.styled-table { width: 100%; border-collapse: collapse; margin-top: 20px; }
.styled-table th, .styled-table td { padding: 12px; border-bottom: 1px solid rgba(255,255,255,0.1); text-align: left; }
.styled-table input { width: 70px; padding: 6px; background: #0f172a; border: 1px solid rgba(255,255,255,0.2); color: #fff; border-radius: 4px; }
.total-bar { display: flex; justify-content: space-between; align-items: center; margin-top: 24px; padding-top: 16px; border-top: 1px solid rgba(255,255,255,0.1); }
.badge { background: #3b82f6; padding: 4px 8px; border-radius: 4px; font-size: 0.85rem; }
.upload-zone { margin: 20px 0; display: flex; gap: 12px; }
</style>
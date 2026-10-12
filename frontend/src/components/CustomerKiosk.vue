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
        <label>Enter Your Customer ID and Name:</label>
        <div class="form-row">
          <input v-model="existingId" placeholder="e.g. CUST-1001" />
          <input v-model="existingName" placeholder="Full Name" />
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
          <textarea v-model="newCust.address" placeholder="House Address 1"></textarea>
          <textarea v-model="newCust.address2" placeholder="House Address 2 (Optional)"></textarea>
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
      <div v-if="customerAddresses.length" class="form-section">
        <label for="delivery-address">Invoice delivery address:</label>
        <select id="delivery-address" v-model="selectedAddress">
          <option v-for="address in customerAddresses" :key="address" :value="address">{{ address }}</option>
        </select>
      </div>

      <div class="upload-zone">
        <input type="file" @change="onFileSelected" accept="image/*" />
        <button :disabled="!selectedFile || loading" class="btn-success" @click="scanSlip">
          {{ loading ? 'Running OCR Scan...' : 'Extract Slip Items' }}
        </button>
      </div>

      <div v-if="ocrMetrics" class="ocr-metrics">
        <span>Extraction: {{ ocrMetrics.extractionPercentage.toFixed(2) }}%</span>
        <span>Confidence: {{ ocrMetrics.confidence.toFixed(2) }}%</span>
      </div>

      <div v-if="extractedItems.length > 0" class="extraction-review">
        <h4>Extracted Items and Matching Results</h4>
        <table class="styled-table">
          <thead>
            <tr><th>Extracted Text</th><th>Quantity</th><th>Result</th><th>Matched Catalog Item</th><th>Source</th></tr>
          </thead>
          <tbody>
            <tr v-for="(item, idx) in extractedItems" :key="idx">
              <td>{{ item.extracted_name }}</td>
              <td>{{ item.requested_qty }}</td>
              <td>{{ item.status }}</td>
              <td>{{ item.godown_item || 'Needs human decision' }}</td>
              <td>{{ item.match_source || 'human review' }}</td>
            </tr>
          </tbody>
        </table>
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

      <div v-if="extractedItems.length > 0 && unresolvedItems.length === 0" class="next-bar">
        <span>All extracted items were matched automatically.</span>
        <button class="btn-success" @click="step = 3">Next: Review Billing</button>
      </div>
    </div>

    <!-- Step 3: Interactive Pre-Billing Cart -->
    <div v-if="step === 3" class="step-container">
      <h3>Step 3: Pre-Billing Review & Stock Synchronization</h3>
      <div class="catalog-search">
        <label for="catalog-search">Add an item from the catalog</label>
        <input id="catalog-search" v-model="catalogSearch" placeholder="Search items by name" autocomplete="off" />
        <div v-if="catalogSearch.trim()" class="catalog-results">
          <p v-if="filteredCatalog.length === 0">No matching items in available stock.</p>
          <div v-for="stockItem in filteredCatalog" :key="stockItem.id" class="catalog-result">
            <span>{{ stockItem.item }} <small>Available: {{ stockItem.quantity }} | ₹{{ stockItem.price }}</small></span>
            <button class="btn-primary" @click="addCatalogItem(stockItem)">Add</button>
          </div>
        </div>
      </div>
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
      <p v-if="error" class="error-banner">{{ error }}</p>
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
      existingName: '',
      newCust: { name: '', email: '', gst_number: '', address: '', address2: '' },
      verifiedCustomer: null,
      selectedAddress: '',
      catalogSearch: '',
      error: null,
      selectedFile: null,
      loading: false,
      cart: [],
      extractedItems: [],
      ocrMetrics: null,
      unresolvedItems: [],
      godownCatalog: [],
      editLogs: []
    }
  },
  computed: {
    customerAddresses() {
      return this.verifiedCustomer
        ? [this.verifiedCustomer.address, this.verifiedCustomer.address2].filter(address => address && address.trim())
        : [];
    },
    filteredCatalog() {
      const search = this.catalogSearch.trim().toLocaleLowerCase();
      if (!search) return [];
      return this.godownCatalog.filter(item => item.item.toLocaleLowerCase().includes(search));
    },
    grandTotal() {
      return this.cart.reduce((sum, r) => sum + (r.quantity * r.unit_price * (1 + r.gst_percentage / 100)), 0);
    }
  },
  methods: {
    async readResponse(res) {
      const text = await res.text();
      try {
        return text ? JSON.parse(text) : {};
      } catch {
        throw new Error(text || `Request failed with status ${res.status}`);
      }
    },
    async handleVerifyExisting() {
      if (!this.existingId.trim() || !this.existingName.trim()) return this.error = "Please enter your Customer ID and name.";
      this.error = null;

      try {
        const res = await fetch('/api/customer/verify-or-register', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ is_new: false, customer_id: this.existingId, name: this.existingName })
        });
        const data = await this.readResponse(res);
        if (!res.ok) throw new Error(data.detail || "Verification failed");

        this.verifiedCustomer = data.customer;
        this.selectedAddress = data.customer.address || data.customer.address2 || '';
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
        const data = await this.readResponse(res);
        if (!res.ok) throw new Error(data.detail || "Registration failed");

        alert(data.is_new
          ? `Registration successful! Your Customer ID is: ${data.customer.id}`
          : (data.message || `Customer profile found. Your Customer ID is: ${data.customer.id}`));
        this.verifiedCustomer = data.customer;
        this.selectedAddress = data.customer.address || data.customer.address2 || '';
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
      
      this.extractedItems = data.extracted_items || [];
      this.ocrMetrics = {
        extractionPercentage: Number(data.extraction_percentage || 0),
        confidence: Number(data.ocr_confidence || 0) * 100
      };
      this.godownCatalog = data.available_godown_catalog || [];
      this.cart = this.extractedItems
        .filter(i => i.status === 'MATCHED')
        .map(i => ({
          item_name: i.godown_item,
          quantity: i.requested_qty,
          unit_price: i.unit_price,
          gst_percentage: i.gst_percentage,
          original_qty: i.requested_qty
        }));
      
      this.unresolvedItems = this.extractedItems.filter(i => i.status === 'UNRESOLVED');
      this.loading = false;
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
    addCatalogItem(stockItem) {
      const existingRow = this.cart.find(row => row.item_name.toLocaleLowerCase() === stockItem.item.toLocaleLowerCase());
      if (existingRow) {
        if (existingRow.quantity >= stockItem.quantity) {
          this.error = `Only ${stockItem.quantity} units of ${stockItem.item} are available.`;
          return;
        }
        existingRow.quantity += 1;
        this.onQuantityChange(existingRow);
      } else {
        this.cart.push({
          item_name: stockItem.item,
          quantity: 1,
          unit_price: Number(stockItem.price),
          gst_percentage: Number(stockItem.gst_percentage),
          original_qty: 1
        });
      }
      this.error = null;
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
      if (!this.cart.length) {
        this.error = 'Add at least one item before generating the bill.';
        return;
      }

      this.loading = true;
      this.error = null;
      const payload = {
        customer_id: this.verifiedCustomer.id,
        delivery_address: this.selectedAddress,
        items: this.cart,
        edit_logs: this.editLogs
      };

      try {
        const res = await fetch('/api/order/finalize', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        });
        const data = await this.readResponse(res);
        if (!res.ok) throw new Error(data.detail || 'Failed to generate the bill.');

        alert(data.email_sent
          ? `Invoice #${data.bill_number} generated successfully! Receipt sent via email.`
          : `Invoice #${data.bill_number} generated successfully, but the receipt email could not be sent.`);
        this.step = 1;
        this.cart = [];
      } catch (err) {
        this.error = err.message;
      } finally {
        this.loading = false;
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
.catalog-search { margin: 18px 0; max-width: 560px; }
.catalog-search label { display: block; margin-bottom: 8px; }
.catalog-search > input { width: 100%; padding: 12px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.2); background: #1e293b; color: #fff; }
.catalog-results { margin-top: 6px; max-height: 240px; overflow-y: auto; border: 1px solid rgba(255,255,255,0.12); border-radius: 6px; background: #172235; }
.catalog-result { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 9px 12px; border-bottom: 1px solid rgba(255,255,255,0.08); }
.catalog-result:last-child { border-bottom: 0; }
.catalog-result small { display: block; margin-top: 3px; color: #94a3b8; }
.catalog-results > p { padding: 12px; color: #cbd5e1; }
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
.next-bar { display: flex; justify-content: space-between; align-items: center; gap: 16px; margin-top: 24px; padding: 16px; border-top: 1px solid rgba(255,255,255,0.1); }
.badge { background: #3b82f6; padding: 4px 8px; border-radius: 4px; font-size: 0.85rem; }
.upload-zone { margin: 20px 0; display: flex; gap: 12px; }
</style>
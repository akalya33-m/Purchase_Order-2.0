<template>
  <div class="card-glass">
    <!-- Step 1: Customer Identity Selection -->
    <div v-show="step === 1" class="step-container">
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
      <div v-show="customerType === 'existing'" class="form-section">
        <label>Enter Your Customer ID and Name:</label>
        <div class="form-row">
          <input v-model="existingId" placeholder="e.g. CUST-1001" />
          <input v-model="existingName" placeholder="Full Name" />
          <button class="btn-primary" @click="handleVerifyExisting">Verify & Proceed</button>
        </div>
      </div>

      <!-- NEW CUSTOMER FORM -->
      <div v-show="customerType === 'new'" class="form-section">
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
    <div v-show="step === 2" class="step-container">
      <div class="header-banner">
        <h3>Step 2: Upload Order Slip</h3>
        <span v-if="verifiedCustomer" class="badge">
          Customer: {{ verifiedCustomer.name }} ({{ verifiedCustomer.id }})
        </span>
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

      <div v-if="recognizedLines.length" class="recognized-lines">
        <h4>Text detected by OCR</h4>
        <p class="matching-help">
          These are the lines the handwriting reader detected. Lines marked “Not parsed” were not sent to item matching.
          OCR can also miss an entire line, so compare this list with the uploaded slip before continuing.
        </p>
        <ul>
          <li v-for="(line, idx) in recognizedLines" :key="idx">
            <span>{{ line.text }}</span>
            <span class="recognized-line-status">
              {{ line.is_item_candidate ? 'Parsed as item' : 'Not parsed' }}
              · {{ (Number(line.confidence || 0) * 100).toFixed(1) }}%
            </span>
          </li>
        </ul>
        <p v-if="ocrMetrics && ocrMetrics.extractionPercentage < 100" class="ocr-warning">
          OCR parsed only {{ extractedItems.length }} item(s) from its detected text. Add all missing products below before continuing.
        </p>
      </div>

      <p v-if="ocrMetrics && !extractedItems.length" class="ocr-warning">
        OCR could not extract any complete item rows. Add each product from the original slip below.
      </p>

      <div v-if="ocrMetrics" class="manual-item-review">
        <h4>Add a missed product from the godown catalog</h4>
        <p class="matching-help">
          Select the correct catalog product and quantity from the original slip. This adds it directly to the bill cart.
        </p>
        <div class="manual-item-controls">
          <input v-model="catalogSearch" placeholder="Search godown products" autocomplete="off" />
          <input v-model.number="reviewCatalogQuantity" type="number" min="1" aria-label="Quantity from original slip" />
        </div>
        <div v-if="catalogSearch.trim()" class="catalog-results">
          <p v-if="filteredCatalog.length === 0">No matching items in available stock.</p>
          <div v-for="stockItem in filteredCatalog" :key="stockItem.id" class="catalog-result">
            <span>{{ stockItem.item }} <small>Available: {{ stockItem.quantity }} | ₹{{ stockItem.price }}</small></span>
            <button class="btn-primary" @click="addCatalogItem(stockItem, reviewCatalogQuantity)">Add missing item</button>
          </div>
        </div>
      </div>

      <div v-if="extractedItems.length > 0" class="extraction-review">
        <h4>Extracted Items and Matching Results</h4>
        <p class="matching-help">
          Expand “Matching trace” to see why an item was matched and whether the LLM returned a result.
        </p>
        <table class="styled-table">
          <thead>
            <tr><th>Extracted Text</th><th>Quantity</th><th>Result</th><th>Matched Catalog Item</th><th>Matching Trace</th></tr>
          </thead>
          <tbody>
            <tr v-for="(item, idx) in extractedItems" :key="idx">
              <td>{{ item.extracted_name }}</td>
              <td>{{ item.requested_qty }}</td>
              <td>{{ item.status }}</td>
              <td>{{ item.godown_item || 'Needs human decision' }}</td>
              <td>
                <details class="matching-details">
                  <summary>{{ item.match_source || 'human review' }} · {{ (Number(item.confidence || 0) * 100).toFixed(1) }}%</summary>
                  <p><strong>Reason:</strong> {{ item.reason || 'No matching explanation was returned.' }}</p>
                  <p v-if="item.match_source === 'groq'"><strong>LLM:</strong> Groq returned a match result.</p>
                  <p v-else-if="item.match_source === 'error'"><strong>LLM:</strong> No successful LLM result was received. The error may have happened before an API request; see the reason above.</p>
                  <p v-else-if="['database', 'override'].includes(item.match_source)"><strong>LLM:</strong> Not called; this item was resolved by an exact catalog match or approved override.</p>
                  <p v-else><strong>LLM:</strong> No LLM result was returned for this item.</p>
                  <p v-if="item.candidates && item.candidates.length"><strong>Candidate catalog items:</strong></p>
                  <ul v-if="item.candidates && item.candidates.length">
                    <li v-for="candidate in item.candidates" :key="candidate.id">
                      {{ candidate.item }} — text similarity {{ (Number(candidate.similarity || 0) * 100).toFixed(1) }}%,
                      stock {{ candidate.quantity }}, price ₹{{ candidate.price }}
                    </li>
                  </ul>
                  <p v-else>No catalog candidates were returned.</p>
                  <p class="matching-score-note">Candidate similarity is a text-ranking score, not LLM confidence.</p>
                  <ol v-if="item.matching_trace && item.matching_trace.length" class="matching-steps">
                    <li v-for="(traceStep, stepIndex) in item.matching_trace" :key="stepIndex">
                      <strong>{{ traceStep.stage }} — {{ traceStep.status }}</strong>
                      <p>{{ traceStep.detail }}</p>
                      <pre v-if="traceStep.data">{{ formatMatchingTraceData(traceStep.data) }}</pre>
                    </li>
                  </ol>
                </details>
              </td>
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

      <div v-if="ocrMetrics && unresolvedItems.length === 0" class="next-bar">
        <label class="review-confirmation">
          <input v-model="reviewConfirmed" type="checkbox" />
          I compared the cart with the original slip and added all missed products and quantities.
        </label>
        <button class="btn-success" :disabled="!reviewConfirmed" @click="step = 3">Next: Review Billing</button>
      </div>
    </div>

    <!-- Step 3: Interactive Pre-Billing Cart -->
    <div v-show="step === 3" class="step-container">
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
      reviewCatalogQuantity: 1,
      reviewConfirmed: false,
      extractedItems: [],
      recognizedLines: [],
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
    formatMatchingTraceData(data) {
      return JSON.stringify(data, null, 2);
    },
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
      this.reviewConfirmed = false;
      const formData = new FormData();
      formData.append('file', this.selectedFile);

      const res = await fetch('/api/ocr/scan', { method: 'POST', body: formData });
      const data = await res.json();
      
      this.extractedItems = data.extracted_items || [];
      this.recognizedLines = data.recognized_lines || [];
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
      const existingRow = this.cart.find(row => row.item_name.toLocaleLowerCase() === g.item.toLocaleLowerCase());
      const alreadyInCart = existingRow ? existingRow.quantity : 0;
      if (alreadyInCart + item.requested_qty > g.quantity) {
        this.error = `Only ${g.quantity - alreadyInCart} units of ${g.item} remain available for this order.`;
        return;
      }
      this.cart.push({
        item_name: g.item,
        quantity: item.requested_qty,
        unit_price: parseFloat(g.price),
        gst_percentage: parseFloat(g.gst_percentage),
        original_qty: item.requested_qty
      });
      this.error = null;
      this.reviewConfirmed = false;
      this.unresolvedItems.splice(idx, 1);
    },
    skipItem(idx) {
      this.unresolvedItems.splice(idx, 1);
      this.reviewConfirmed = false;
    },
    addCatalogItem(stockItem, quantity = 1) {
      if (!Number.isInteger(quantity) || quantity < 1 || quantity > stockItem.quantity) {
        this.error = `Enter a quantity between 1 and ${stockItem.quantity} for ${stockItem.item}.`;
        return;
      }
      const existingRow = this.cart.find(row => row.item_name.toLocaleLowerCase() === stockItem.item.toLocaleLowerCase());
      if (existingRow) {
        if (existingRow.quantity + quantity > stockItem.quantity) {
          this.error = `Only ${stockItem.quantity} units of ${stockItem.item} are available.`;
          return;
        }
        existingRow.quantity += quantity;
        this.onQuantityChange(existingRow);
      } else {
        this.cart.push({
          item_name: stockItem.item,
          quantity,
          unit_price: Number(stockItem.price),
          gst_percentage: Number(stockItem.gst_percentage),
          original_qty: quantity
        });
      }
      this.error = null;
      this.reviewCatalogQuantity = 1;
      this.reviewConfirmed = false;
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
.matching-help, .matching-score-note { color: #94a3b8; font-size: 0.85rem; margin-top: 8px; }
.matching-details { min-width: 220px; }
.matching-details summary { cursor: pointer; color: #93c5fd; }
.matching-details p, .matching-details ul { margin-top: 8px; }
.matching-details ul { padding-left: 20px; }
.matching-details li { margin-top: 4px; }
.matching-steps { margin: 12px 0 0; padding-left: 22px; }
.matching-steps > li { margin-top: 10px; }
.matching-steps pre { max-height: 320px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; background: #0f172a; padding: 10px; border-radius: 6px; font-size: 0.75rem; margin-top: 6px; }
.recognized-lines { margin-top: 20px; padding: 16px; border: 1px solid rgba(255,255,255,0.1); border-radius: 10px; background: rgba(15,23,42,0.45); }
.recognized-lines ul { list-style: none; margin-top: 10px; }
.recognized-lines li { display: flex; justify-content: space-between; gap: 12px; padding: 8px 0; border-bottom: 1px solid rgba(255,255,255,0.08); }
.recognized-line-status { color: #94a3b8; white-space: nowrap; }
.ocr-warning { margin-top: 12px; color: #fbbf24; }
.manual-item-review { margin-top: 16px; padding: 16px; border: 1px solid rgba(59,130,246,0.35); border-radius: 10px; background: rgba(37,99,235,0.08); }
.manual-item-controls { display: flex; gap: 10px; margin-top: 10px; }
.manual-item-controls input { padding: 10px; background: #0f172a; border: 1px solid rgba(255,255,255,0.2); color: #fff; border-radius: 6px; }
.manual-item-controls input:first-child { flex: 1; }
.manual-item-controls input[type="number"] { width: 120px; }
.review-confirmation { display: flex; align-items: center; gap: 8px; }
.review-confirmation input { width: 18px; height: 18px; }
.total-bar { display: flex; justify-content: space-between; align-items: center; margin-top: 24px; padding-top: 16px; border-top: 1px solid rgba(255,255,255,0.1); }
.next-bar { display: flex; justify-content: space-between; align-items: center; gap: 16px; margin-top: 24px; padding: 16px; border-top: 1px solid rgba(255,255,255,0.1); }
.badge { background: #3b82f6; padding: 4px 8px; border-radius: 4px; font-size: 0.85rem; }
.upload-zone { margin: 20px 0; display: flex; gap: 12px; }
</style>
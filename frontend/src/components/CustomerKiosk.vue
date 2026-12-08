<template>
  <div class="card-glass">
    <div class="journey-steps" aria-label="Order progress">
      <div :class="{ current: step === 1, complete: step > 1 }" :aria-current="step === 1 ? 'step' : null"><span>01</span><div><strong>Customer</strong><small>Get started</small></div></div>
      <i></i>
      <div :class="{ current: step === 2, complete: step > 2 }" :aria-current="step === 2 ? 'step' : null"><span>02</span><div><strong>Order</strong><small>Add your items</small></div></div>
      <i></i>
      <div :class="{ current: step === 3 }" :aria-current="step === 3 ? 'step' : null"><span>03</span><div><strong>Billing</strong><small>Review & send</small></div></div>
    </div>
    <!-- Step 1: Customer Identity Selection -->
    <div v-if="step === 1" class="step-container">
      <div class="step-intro"><div><span class="step-eyebrow">CUSTOMER DETAILS</span><h3>Step 1: Select Customer Status</h3><p>Verify an existing customer or register a new profile before billing.</p></div><span class="step-decoration" aria-hidden="true">✦</span></div>

      <div class="toggle-group customer-type-choices">
        <button 
          type="button"
          class="customer-choice existing-choice"
          :class="{ active: customerType === 'existing' }"
          :aria-pressed="customerType === 'existing'"
          @click="customerType = 'existing'">
          <span class="choice-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8" r="3.2"/><path d="M5 19c.6-3.3 3.2-5 7-5s6.4 1.7 7 5"/><path d="M17.5 5.5h3m-1.5-1.5v3"/></svg>
          </span>
          <span class="choice-copy"><strong>Existing Customer</strong><small>Continue with your customer ID</small></span>
          <span class="choice-indicator" aria-hidden="true">{{ customerType === 'existing' ? '✓' : '→' }}</span>
        </button>
        <button 
          type="button"
          class="customer-choice new-choice"
          :class="{ active: customerType === 'new' }"
          :aria-pressed="customerType === 'new'"
          @click="customerType = 'new'">
          <span class="choice-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="8" r="3.2"/><path d="M2.5 19c.5-3.3 3-5 6.5-5 1.4 0 2.7.3 3.7.8M18 12v7m-3.5-3.5h7"/></svg>
          </span>
          <span class="choice-copy"><strong>New Customer</strong><small>Create your customer profile</small></span>
          <span class="choice-indicator" aria-hidden="true">{{ customerType === 'new' ? '✓' : '→' }}</span>
        </button>
      </div>

      <!-- EXISTING CUSTOMER FORM -->
      <div v-show="customerType === 'existing'" class="form-section">
        <label>Enter Your Customer ID and Name:</label>
        <div class="form-row">
          <input v-model="existingId" placeholder="e.g. CUST-1001" />
          <input v-model="existingName" placeholder="Full Name" />
          <button class="btn-primary" @click="handleVerifyExisting">Verify & Proceed</button>
          <button class="btn-success" @click="loadExistingForEdit">Load for Update</button>
        </div>
        <div v-if="showProfileEditor" class="profile-editor">
          <h4>Update Existing Profile</h4>
          <div class="grid-form">
            <input v-model="profileEditForm.name" placeholder="Full Name *" />
            <input v-model="profileEditForm.email" placeholder="Email Address *" />
            <input v-model="profileEditForm.gst_number" placeholder="Govt GST Number (Optional)" />
            <textarea v-model="profileEditForm.address" placeholder="House Address 1"></textarea>
            <textarea v-model="profileEditForm.address2" placeholder="House Address 2 (Optional)"></textarea>
          </div>
          <div class="profile-editor-actions">
            <button class="btn-primary" @click="saveProfileUpdates">Save Profile Updates</button>
            <button class="btn-success" @click="handleVerifyExisting">Proceed to OCR</button>
          </div>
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
      <div class="order-mode">
        <h4>How would you like to add your items?</h4>
        <div class="toggle-group">
          <button
            type="button"
            :class="{ active: orderMode === 'ocr' }"
            @click="orderMode = 'ocr'"
          >
            With OCR
          </button>
          <button
            type="button"
            :class="{ active: orderMode === 'manual' }"
            @click="startManualSelection"
            :disabled="loading"
          >
            Without OCR
          </button>
        </div>
        <p v-if="orderMode === 'manual'" class="mode-help">
          Search the catalog, add the items you want, and choose their quantities.
        </p>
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

      <div v-if="matchingResultRows.length > 0" class="extraction-review">
        <h4>Extracted Items and Matching Results</h4>
        <p class="matching-help">
          Expand the matching result to see why each line was parsed or not parsed.
        </p>
        <table class="styled-table">
          <thead>
            <tr><th>Extracted Text</th><th>Quantity</th><th>Result</th><th>Matched Catalog Item</th><th>Matching Trace</th></tr>
          </thead>
          <tbody>
            <tr v-for="(item, idx) in matchingResultRows" :key="item.rowKey || idx">
              <td>{{ item.extracted_name }}</td>
              <td>{{ item.rowType === 'not-parsed' ? '—' : (item.status === 'QUANTITY_REQUIRED' ? 'Required' : item.requested_qty) }}</td>
              <td>{{ item.status === 'MATCHED' ? 'MATCHED' : (item.status === 'QUANTITY_REQUIRED' ? 'QUANTITY REQUIRED' : 'UNMATCHED') }}</td>
              <td>{{ item.godown_item || (item.rowType === 'not-parsed' ? '—' : 'Needs human decision') }}</td>
              <td>
                <details v-if="item.rowType === 'not-parsed'" class="matching-details">
                  <summary>groq · {{ item.groq_reasoning ? 'explanation' : 'unavailable' }}</summary>
                  <p v-if="item.parse_reason"><strong>Parser:</strong> {{ item.parse_reason }}</p>
                  <p v-if="item.groq_reasoning"><strong>Groq reason:</strong> {{ item.groq_reasoning }}</p>
                  <p v-else><strong>Groq reason unavailable:</strong> {{ item.groq_error || 'No explanation was returned.' }}</p>
                </details>
                <details v-else class="matching-details">
                  <summary>{{ item.match_source || 'human review' }} · {{ (Number(item.confidence || 0) * 100).toFixed(1) }}%</summary>
                  <p><strong>{{ item.match_source === 'groq' ? 'Groq reason' : 'Reason' }}:</strong> {{ item.reason || 'No matching explanation was returned.' }}</p>
                  <p v-if="item.match_source === 'groq'"><strong>LLM:</strong> Groq returned a match result.</p>
                  <p v-else-if="item.match_source === 'error'"><strong>LLM:</strong> No successful LLM result was received.</p>
                  <p v-else-if="['database', 'override'].includes(item.match_source)"><strong>LLM:</strong> Not called; resolved from exact/override match.</p>
                  <p v-else><strong>LLM:</strong> No LLM result was returned.</p>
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
          <p>
            <strong>Extracted Item:</strong> "{{ item.extracted_name }}"
            <span v-if="item.requested_qty"> (Requested: {{ item.requested_qty }})</span>
          </p>
          <p class="reason-text">Reason: {{ unresolvedReason(item) }}</p>

          <div v-if="item.status === 'QUANTITY_REQUIRED'" class="quantity-review">
            <label>
              Quantity
              <input
                type="number"
                min="1"
                :max="item.available_qty || undefined"
                v-model.number="item.enteredQuantity"
              />
            </label>
            <button class="btn-success" @click="confirmMissingQuantity(item, idx)">
              Continue with Quantity
            </button>
          </div>

          <div class="resolution-actions">
            <button class="btn-primary" @click="item.showSearch = !item.showSearch">Replace Item</button>
            <button class="btn-warning" @click="skipItem(idx)">Skip Item</button>
          </div>
          <div v-if="item.showSearch" class="replacement-search">
            <input
              v-model="item.searchText"
              class="replacement-search-input"
              placeholder="Search by item spelling..."
              autocomplete="off"
              @focus="refreshCatalog"
            />
            <div v-if="item.searchText && replacementCandidates(item).length" class="catalog-results">
              <button
                type="button"
                v-for="candidate in replacementCandidates(item)"
                :key="candidate.id"
                class="catalog-result replacement-result"
                @click="applyReplacement(item, idx, candidate)"
              >
                <span>{{ candidate.item }} <small>Available: {{ candidate.quantity }} | ₹{{ candidate.price }}</small></span>
              </button>
            </div>
            <p v-else-if="item.searchText" class="no-result-text">No similar items found in godown stock.</p>
          </div>
        </div>
      </div>

      <div v-if="ocrMetrics && unresolvedItems.length === 0" class="next-bar">
        <label class="review-confirmation">
          <input v-model="reviewConfirmed" type="checkbox" />
          I compared the cart with the original slip and added all missed products and quantities.
        </label>
        <button class="btn-success" :disabled="!reviewConfirmed" @click="enterCheckout">Next: Review Billing</button>
      </div>
    </div>

    <!-- Step 3: Interactive Pre-Billing Cart -->
    <div v-show="step === 3" class="step-container">
      <h3>Step 3: Pre-Billing Review & Stock Synchronization</h3>
      <div class="catalog-search">
        <label for="catalog-search">Add an item from the catalog</label>
        <input id="catalog-search" v-model="catalogSearch" placeholder="Search items by name" autocomplete="off" @focus="refreshCatalog" @change="recordCatalogSearch" />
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
import { apiFetch } from '../api.js'

export default {
  name: 'CustomerKiosk',
  // Holds the active customer, OCR results, unresolved lines, and the draft cart.
  data() {
    return {
      step: 1,
      customerType: 'existing',
      orderMode: 'ocr',
      existingId: '',
      existingName: '',
      showProfileEditor: false,
      profileEditForm: { name: '', email: '', gst_number: '', address: '', address2: '' },
      newCust: { name: '', email: '', gst_number: '', address: '', address2: '' },
      verifiedCustomer: null,
      selectedAddress: '',
      catalogSearch: '',
      lastReportedSearch: '',
      error: null,
      selectedFile: null,
      loading: false,
      scanGuardId: null,
      cart: [],
      orderSessionId: null,
      reviewConfirmed: false,
      extractedItems: [],
      recognizedLines: [],
      ocrMetrics: null,
      unresolvedItems: [],
      godownCatalog: [],
      editLogs: []
    }
  },
  // Derived state keeps address choices, searchable stock, totals, and OCR rows in sync.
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
      return this.cart.reduce((sum, r) => {
        const qty = this.normalizeQuantity(r.quantity);
        return sum + (qty * r.unit_price * (1 + r.gst_percentage / 100));
      }, 0);
    },
    matchingResultRows() {
      if (!this.recognizedLines.length) return this.extractedItems;
      let itemIndex = 0;
      const rows = this.recognizedLines.map((line, lineIndex) => {
        if (line.is_item_candidate || line.quantity_pending) {
          return this.extractedItems[itemIndex++] || null;
        }
        return {
          rowKey: `unparsed-${lineIndex}`,
          rowType: 'not-parsed',
          extracted_name: line.text,
          requested_qty: null,
          status: 'UNMATCHED',
          parse_reason: line.parse_reason,
          groq_reasoning: line.groq_reasoning,
          groq_error: line.groq_error
        };
      }).filter(Boolean);
      return rows.concat(this.extractedItems.slice(itemIndex));
    }
  },
  methods: {
    // Shared formatting and response helpers keep API errors readable in the kiosk.
    normalizeQuantity(value) {
      const parsed = Number(value);
      if (!Number.isFinite(parsed) || parsed <= 0) return 1;
      return Math.floor(parsed);
    },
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
    createOrderSessionId() {
      if (globalThis.crypto && typeof globalThis.crypto.randomUUID === 'function') {
        return globalThis.crypto.randomUUID();
      }
      return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, char => {
        const random = Math.random() * 16 | 0;
        return (char === 'x' ? random : (random & 0x3 | 0x8)).toString(16);
      });
    },
    // Activity events power funnel and product-interest reports independently of billing.
    startOrderSession() {
      this.orderSessionId = this.createOrderSessionId();
      this.lastReportedSearch = '';
      this.recordOrderActivity('session_started');
    },
    recordOrderActivity(eventType, details = {}) {
      if (!this.orderSessionId) return;
      apiFetch('/api/customer/order-activity', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: this.orderSessionId,
          customer_id: this.verifiedCustomer && this.verifiedCustomer.id,
          event_type: eventType,
          ...details
        })
      }).then(async res => {
        if (!res.ok) {
          const data = await this.readResponse(res);
          throw new Error(data.detail || `Activity tracking failed (${res.status}).`);
        }
      }).catch(err => console.warn('Order activity was not recorded:', err));
    },
    recordItemAdded(row) {
      this.recordOrderActivity('item_requested', {
        item_name: row.item_name,
        quantity: this.normalizeQuantity(row.quantity)
      });
      this.recordOrderActivity('item_added', {
        item_name: row.item_name,
        quantity: this.normalizeQuantity(row.quantity)
      });
    },
    enterCheckout() {
      this.step = 3;
      this.recordOrderActivity('checkout_started', { channel: this.orderMode });
    },
    recordCatalogSearch() {
      const searchTerm = this.catalogSearch.trim();
      const normalizedTerm = searchTerm.toLocaleLowerCase();
      if (!searchTerm || normalizedTerm === this.lastReportedSearch) return;
      this.lastReportedSearch = normalizedTerm;
      this.recordOrderActivity('item_searched', {
        item_name: searchTerm.slice(0, 200),
        channel: 'manual'
      });
    },
    async handleVerifyExisting() {
      if (!this.existingId.trim() || !this.existingName.trim()) return this.error = "Please enter your Customer ID and name.";
      this.error = null;

      try {
        const res = await apiFetch('/api/customer/verify-or-register', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ is_new: false, customer_id: this.existingId, name: this.existingName })
        });
        const data = await this.readResponse(res);
        if (!res.ok) throw new Error(data.detail || "Verification failed");

        this.verifiedCustomer = data.customer;
        this.selectedAddress = data.customer.address || data.customer.address2 || '';
        this.startOrderSession();
        this.step = 2;
      } catch (err) {
        this.error = err.message;
      }
    },
    // Existing customer profile changes require identity details already entered at step 1.
    async loadExistingForEdit() {
      if (!this.existingId.trim() || !this.existingName.trim()) {
        this.error = "Please enter your Customer ID and name.";
        return;
      }
      this.error = null;
      try {
        const res = await apiFetch('/api/customer/verify-or-register', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ is_new: false, customer_id: this.existingId, name: this.existingName })
        });
        const data = await this.readResponse(res);
        if (!res.ok) throw new Error(data.detail || "Verification failed");
        this.verifiedCustomer = data.customer;
        this.profileEditForm = {
          name: data.customer.name || '',
          email: data.customer.email || '',
          gst_number: data.customer.gst_number || '',
          address: data.customer.address || '',
          address2: data.customer.address2 || ''
        };
        this.showProfileEditor = true;
      } catch (err) {
        this.error = err.message;
      }
    },
    async saveProfileUpdates() {
      if (!this.existingId.trim() || !this.existingName.trim()) {
        this.error = "Customer ID and current name are required.";
        return;
      }
      if (!this.profileEditForm.name.trim() || !this.profileEditForm.email.trim()) {
        this.error = "Name and email are required.";
        return;
      }
      this.error = null;
      try {
        const res = await apiFetch('/api/customer/update-profile', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            customer_id: this.existingId,
            current_name: this.existingName,
            ...this.profileEditForm
          })
        });
        const data = await this.readResponse(res);
        if (!res.ok) throw new Error(data.detail || "Profile update failed");
        this.verifiedCustomer = data.customer;
        this.existingName = data.customer.name;
        this.selectedAddress = data.customer.address || data.customer.address2 || '';
        alert(data.message || "Profile updated successfully.");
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
        const res = await apiFetch('/api/customer/verify-or-register', {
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
        this.startOrderSession();
        this.step = 2;
      } catch (err) {
        this.error = err.message;
      }
    },
    // Catalog refresh and manual mode provide an alternative when no order slip is scanned.
    sellableStock(data) {
      return (Array.isArray(data) ? data : []).filter(item => Number(item.quantity) > 0 && Number(item.price) > 0);
    },
    // Re-read godown stock so items added from supplier bills appear in search without a page reload.
    async refreshCatalog() {
      try {
        const res = await apiFetch('/api/catalog/stock');
        if (res.ok) this.godownCatalog = this.sellableStock(await res.json());
      } catch {
        // keep the last loaded catalog
      }
    },
    onFileSelected(e) { this.selectedFile = e.target.files[0]; },
    async startManualSelection() {
      this.orderMode = 'manual';
      this.recordOrderActivity('order_mode_selected', { channel: 'manual' });
      this.loading = true;
      this.error = null;
      try {
        const res = await apiFetch('/api/catalog/stock');
        const data = await this.readResponse(res);
        if (!res.ok) throw new Error(data.detail || 'Unable to load the item catalog.');
        this.godownCatalog = this.sellableStock(data);
        this.enterCheckout();
      } catch (err) {
        this.orderMode = 'ocr';
        this.error = err.message || 'Unable to load the item catalog.';
      } finally {
        this.loading = false;
      }
    },
    async scanSlip() {
      if (!this.selectedFile) {
        this.error = 'Please choose an image file before scanning.';
        return;
      }
      this.orderMode = 'ocr';
      this.recordOrderActivity('order_mode_selected', { channel: 'ocr' });
      this.loading = true;
      this.error = null;
      this.reviewConfirmed = false;
      if (this.scanGuardId) clearTimeout(this.scanGuardId);
      this.scanGuardId = setTimeout(() => {
        this.loading = false;
        this.error = 'OCR scan timed out. Please try again with a clearer image.';
      }, 130000);
      try {
        const formData = new FormData();
        formData.append('file', this.selectedFile);
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 120000);
        let res;
        try {
          res = await apiFetch('/api/ocr/scan', { method: 'POST', body: formData, signal: controller.signal });
        } finally {
          clearTimeout(timeoutId);
        }
        const data = await this.readResponse(res);
        if (!res.ok) throw new Error(data.detail || 'OCR scan failed.');
        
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
            quantity: this.normalizeQuantity(i.requested_qty),
            unit_price: i.unit_price,
            gst_percentage: i.gst_percentage,
            original_qty: this.normalizeQuantity(i.requested_qty)
          }));
        this.extractedItems.forEach(item => {
          const itemName = item.godown_item || item.extracted_name;
          if (!itemName) return;
          const quantity = Number(item.requested_qty) > 0
            ? this.normalizeQuantity(item.requested_qty)
            : null;
          this.recordOrderActivity('item_requested', { item_name: itemName, quantity });
          if (item.status === 'MATCHED') {
            this.recordOrderActivity('item_added', { item_name: itemName, quantity });
          } else if (item.status === 'UNRESOLVED') {
            const isUnavailable = Number(item.available_qty) <= 0
              || /out of stock|insufficient stock/i.test(item.reason || '');
            this.recordOrderActivity(isUnavailable ? 'item_unavailable' : 'item_unmatched', {
              item_name: itemName,
              quantity
            });
          }
        });
        
        const unresolvedMatchedRows = this.extractedItems
          .filter(i => ['UNRESOLVED', 'QUANTITY_REQUIRED'].includes(i.status))
          .map(i => ({ ...i, rowType: 'parsed-unresolved', showSearch: false, searchText: '', enteredQuantity: null }));
        const unresolvedUnparsedRows = (this.recognizedLines || [])
          .filter(line => !line.is_item_candidate && !line.quantity_pending)
          .map((line, idx) => ({
            rowType: 'not-parsed',
            rowKey: `not-parsed-${idx}`,
            extracted_name: line.text,
            requested_qty: null,
            status: 'UNRESOLVED',
            parse_reason: line.parse_reason,
            groq_reasoning: line.groq_reasoning,
            groq_error: line.groq_error,
            showSearch: false,
            searchText: ''
          }));
        this.unresolvedItems = [...unresolvedMatchedRows, ...unresolvedUnparsedRows];
      } catch (err) {
        if (err.name === 'AbortError') {
          this.error = 'OCR scan timed out. Please try again with a clearer image.';
          return;
        }
        this.error = err.message || 'Failed to scan the image.';
      } finally {
        if (this.scanGuardId) {
          clearTimeout(this.scanGuardId);
          this.scanGuardId = null;
        }
        this.loading = false;
      }
    },
    // Human review handles uncertain quantities, substitutions, and items the customer skips.
    unresolvedReason(item) {
      return item.reason || item.parse_reason || item.groq_reasoning || item.groq_error || 'Needs manual review.';
    },
    confirmMissingQuantity(item, idx) {
      const quantity = this.normalizeQuantity(item.enteredQuantity);
      if (!item.godown_item || quantity < 1) {
        this.error = 'Enter a valid quantity before continuing.';
        return;
      }
      if (item.available_qty > 0 && quantity > item.available_qty) {
        this.error = `Only ${item.available_qty} units of ${item.godown_item} are available.`;
        return;
      }
      this.cart.push({
        item_name: item.godown_item,
        quantity,
        unit_price: Number(item.unit_price),
        gst_percentage: Number(item.gst_percentage),
        original_qty: quantity
      });
      this.recordItemAdded(this.cart[this.cart.length - 1]);
      this.unresolvedItems.splice(idx, 1);
      this.error = null;
      this.reviewConfirmed = false;
    },
    replacementCandidates(item) {
      const q = (item.searchText || '').trim().toLocaleLowerCase();
      if (!q) return [];
      const token = q.replace(/\s+/g, '');
      return this.godownCatalog
        .map(stock => {
          const name = String(stock.item || '').toLocaleLowerCase();
          const compact = name.replace(/\s+/g, '');
          let score = 0;
          if (name.includes(q)) score += 3;
          if (compact.includes(token)) score += 2;
          if (name.startsWith(q)) score += 2;
          if (compact.startsWith(token)) score += 1;
          return { stock, score };
        })
        .filter(row => row.score > 0)
        .sort((a, b) => b.score - a.score || a.stock.item.localeCompare(b.stock.item))
        .slice(0, 8)
        .map(row => row.stock);
    },
    applyReplacement(item, idx, g) {
      if (!g) return;
      const replacementQty = item.requested_qty && item.requested_qty > 0
        ? this.normalizeQuantity(item.requested_qty)
        : 1;
      const existingRow = this.cart.find(
        row => row.item_name.toLocaleLowerCase() === g.item.toLocaleLowerCase()
      );
      const alreadyInCart = existingRow ? this.normalizeQuantity(existingRow.quantity) : 0;
      const availableQty = Number(g.quantity) || 0;
      if (alreadyInCart + replacementQty > availableQty) {
        this.error = `Only ${Math.max(0, availableQty - alreadyInCart)} units of ${g.item} remain available for this order.`;
        return;
      }
      this.cart.push({
        item_name: g.item,
        quantity: replacementQty,
        unit_price: parseFloat(g.price),
        gst_percentage: parseFloat(g.gst_percentage),
        original_qty: replacementQty
      });
      this.recordItemAdded(this.cart[this.cart.length - 1]);
      this.unresolvedItems.splice(idx, 1);
      this.error = null;
      this.reviewConfirmed = false;
    },
    skipItem(idx) {
      const item = this.unresolvedItems[idx];
      if (item && item.extracted_name) {
        this.recordOrderActivity('item_skipped', {
          item_name: item.godown_item || item.extracted_name,
          quantity: this.normalizeQuantity(item.requested_qty)
        });
      }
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
        this.recordItemAdded(this.cart[this.cart.length - 1]);
      }
      this.error = null;
      this.reviewConfirmed = false;
    },
    // Cart edits are tracked for audit/reporting; final submission commits the order.
    onQuantityChange(row) {
      const previousQuantity = this.normalizeQuantity(row.original_qty);
      row.quantity = this.normalizeQuantity(row.quantity);
      if (row.quantity !== previousQuantity) {
        if (row.quantity > previousQuantity) {
          this.recordOrderActivity('item_requested', {
            item_name: row.item_name,
            quantity: row.quantity - previousQuantity
          });
        }
        this.recordOrderActivity('item_quantity_changed', {
          item_name: row.item_name,
          previous_quantity: previousQuantity,
          quantity: row.quantity
        });
      }
      this.editLogs.push({
        edit_stage: 'PRE_BILLING',
        item_name: row.item_name,
        old_quantity: row.original_qty,
        new_quantity: row.quantity
      });
      row.original_qty = row.quantity;
    },
    calculateLineTotal(row) {
      const qty = this.normalizeQuantity(row.quantity);
      return (qty * row.unit_price * (1 + row.gst_percentage / 100)).toFixed(2);
    },
    removeFromCart(idx) {
      const row = this.cart[idx];
      if (row) {
        this.recordOrderActivity('item_removed', {
          item_name: row.item_name,
          quantity: this.normalizeQuantity(row.quantity)
        });
      }
      this.cart.splice(idx, 1);
    },
    async finalizeInvoice() {
      if (!this.cart.length) {
        this.error = 'Add at least one item before generating the bill.';
        return;
      }

      this.loading = true;
      this.error = null;
      const normalizedItems = this.cart.map(row => ({
        ...row,
        quantity: this.normalizeQuantity(row.quantity)
      }));
      this.cart = normalizedItems;
      const payload = {
        customer_id: this.verifiedCustomer.id,
        delivery_address: this.selectedAddress,
        items: normalizedItems,
        edit_logs: this.editLogs,
        session_id: this.orderSessionId,
        order_mode: this.orderMode
      };

      try {
        const res = await apiFetch('/api/order/finalize', {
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
        this.orderMode = 'ocr';
        this.cart = [];
        this.orderSessionId = null;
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
/* Customer forms and searchable inventory controls used across the three steps. */
.toggle-group { display: flex; gap: 12px; margin: 20px 0; }
.toggle-group button { flex: 1; padding: 12px; border: 1px solid rgba(255,255,255,0.2); background: rgba(15,23,42,0.6); color: #94a3b8; border-radius: 8px; font-weight: 600; cursor: pointer; }
.toggle-group button.active { background: #2563eb; color: #fff; border-color: #3b82f6; }
.grid-form { display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px; margin: 15px 0; }
.grid-form input, .grid-form textarea { padding: 10px; background: #1e293b; border: 1px solid rgba(255,255,255,0.1); border-radius: 6px; color: #fff; }
.form-row { display: flex; gap: 12px; margin-top: 10px; }
.form-row input { flex: 1; padding: 12px; border-radius: 8px; border: 1px solid rgba(255,255,255,0.2); background: #1e293b; color: #fff; }
.profile-editor { margin-top: 16px; padding: 14px; border: 1px solid rgba(59,130,246,0.35); border-radius: 10px; background: rgba(37,99,235,0.08); }
.profile-editor-actions { display: flex; gap: 10px; margin-top: 10px; }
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
/* Unresolved OCR rows need a distinct review state and clear replacement actions. */
.resolution-section { margin-top: 24px; background: rgba(220, 38, 38, 0.1); border: 1px solid rgba(220, 38, 38, 0.3); padding: 16px; border-radius: 12px; }
.resolution-card { background: #1e293b; padding: 12px; border-radius: 8px; margin-top: 10px; }
.resolution-actions { display: flex; gap: 10px; margin-top: 10px; }
.resolution-actions select { flex: 1; background: #0f172a; color: #fff; padding: 8px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.2); }
.replacement-search { margin-top: 10px; }
.replacement-search-input { width: 100%; padding: 10px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.2); background: #0f172a; color: #fff; }
.replacement-result { width: 100%; border: none; text-align: left; background: transparent; color: inherit; cursor: pointer; }
.no-result-text { color: #cbd5e1; font-size: 0.85rem; margin-top: 8px; }
.styled-table { width: 100%; border-collapse: collapse; margin-top: 20px; }
.styled-table th, .styled-table td { padding: 12px; border-bottom: 1px solid rgba(255,255,255,0.1); text-align: left; }
.styled-table input { width: 70px; padding: 6px; background: #0f172a; border: 1px solid rgba(255,255,255,0.2); color: #fff; border-radius: 4px; }
/* Explanations preserve the matching evidence so staff can audit automatic decisions. */
.matching-help, .matching-score-note { color: #94a3b8; font-size: 0.85rem; margin-top: 8px; }
.matching-details { min-width: 220px; }
.matching-details summary { cursor: pointer; color: #93c5fd; }
.matching-details p, .matching-details ul { margin-top: 8px; }
.matching-details ul { padding-left: 20px; }
.matching-details li { margin-top: 4px; }
.matching-steps { margin: 12px 0 0; padding-left: 22px; }
.matching-steps > li { margin-top: 10px; }
.matching-steps pre { max-height: 320px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; background: #0f172a; padding: 10px; border-radius: 6px; font-size: 0.75rem; margin-top: 6px; }
.review-confirmation { display: flex; align-items: center; gap: 8px; }
.review-confirmation input { width: 18px; height: 18px; }
.total-bar { display: flex; justify-content: space-between; align-items: center; margin-top: 24px; padding-top: 16px; border-top: 1px solid rgba(255,255,255,0.1); }
.next-bar { display: flex; justify-content: space-between; align-items: center; gap: 16px; margin-top: 24px; padding: 16px; border-top: 1px solid rgba(255,255,255,0.1); }
.badge { background: #3b82f6; padding: 4px 8px; border-radius: 4px; font-size: 0.85rem; }
.upload-zone { margin: 20px 0; display: flex; gap: 12px; }
</style>
<template>
  <div class="supplier-panel">
    <!-- Supplier scans remain drafts until a person checks the extracted fields and rows. -->
    <h4>Upload Supplier Bill</h4>
    <p class="section-desc">
      Upload the supplier's digital bill. Items and quantities are extracted, then you review them before
      the godown stock is updated. New items use the bill rate as buying price and get a selling price ₹2 higher.
      GST is copied only when a rate is present on the bill.
    </p>

    <!-- Each stage separates unreviewed OCR, editable data, and confirmed results. -->
    <div v-if="stage === 'upload'" class="upload-box">
      <input type="file" accept="image/*" @change="onFile" :disabled="busy" />
      <button class="btn-primary" :disabled="!file || busy" @click="scan">
        {{ busy ? 'Scanning bill...' : 'Scan Bill' }}
      </button>
    </div>

    <template v-if="stage === 'review'">
      <p v-if="alreadyRecorded" class="msg error">
        This supplier invoice was already added to the godown. Confirming will be rejected.
      </p>
      <p v-for="w in warnings" :key="w" class="msg warn">{{ w }}</p>
      <p v-if="rows.some(needsQuantityReview)" class="msg warn">
        Some quantities need human review. Enter a correct whole-number quantity for each flagged row before confirming.
      </p>

      <div class="meta-grid">
        <div class="field"><label>Supplier name *</label><input v-model="supplierName" @input="alreadyRecorded = false" /></div>
        <div class="field"><label>Invoice number *</label><input v-model="invoiceNumber" @input="alreadyRecorded = false" /></div>
        <div class="field"><label>Bill date</label><input type="date" v-model="billDate" /></div>
      </div>

      <table class="styled-table">
        <thead>
          <tr>
            <th>Item name on bill</th>
            <th>Qty *</th>
            <th>Buying price (₹)</th>
            <th>GST % (optional)</th>
            <th>Add to godown item</th>
            <th>Status</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, i) in rows" :key="i">
            <td><input v-model="row.item_name" class="wide" /></td>
            <td>
              <input
                type="number"
                min="1"
                max="1000000"
                step="1"
                :placeholder="needsQuantityReview(row) ? 'Enter quantity' : ''"
                v-model.number="row.quantity"
                class="narrow"
              />
            </td>
            <td><input type="number" min="0" step="0.01" v-model.number="row.unit_cost" class="narrow" /></td>
            <td>
              <input
                v-if="!row.godown_item_id"
                type="number"
                min="0"
                max="100"
                step="0.01"
                v-model.number="row.gst_percentage"
                class="narrow"
                placeholder="Optional"
              />
              <span v-else>Existing GST kept</span>
            </td>
            <td>
              <select v-model="row.godown_item_id">
                <option :value="null">➕ Create as new item</option>
                <option v-for="s in stock" :key="s.id" :value="s.id">{{ s.item }} (stock {{ s.quantity }})</option>
              </select>
            </td>
            <td>
              <span v-if="row.godown_item_id" class="badge ok">Adds to stock</span>
              <span v-else class="badge new">New item</span>
              <span v-if="needsQuantityReview(row)" class="badge review">Quantity needs review</span>
              <div v-for="w in row.warnings || []" :key="w" class="row-warn">{{ w }}</div>
            </td>
            <td><button class="btn-danger" @click="rows.splice(i, 1)">Remove</button></td>
          </tr>
          <tr v-if="rows.length === 0"><td colspan="7">No rows. Add a row manually or scan another bill.</td></tr>
        </tbody>
      </table>

      <div class="actions">
        <button class="btn-secondary" @click="addRow">+ Add row</button>
        <button class="btn-secondary" :disabled="busy" @click="reset">Cancel</button>
        <button class="btn-success" :disabled="busy || rows.length === 0" @click="confirm">
          {{ busy ? 'Saving...' : 'Confirm & Add to Godown' }}
        </button>
      </div>
    </template>

    <template v-if="stage === 'done'">
      <p class="msg ok">Bill saved. Godown stock has been updated.</p>
      <table class="styled-table">
        <thead><tr><th>Item</th><th>Added</th><th>New stock</th><th>Next step</th></tr></thead>
        <tbody>
          <tr v-for="r in result" :key="r.item">
            <td>{{ r.item }}</td>
            <td>+{{ r.added_quantity }}</td>
            <td>{{ r.new_stock }}</td>
            <td>
              <span v-if="r.is_new_item" class="badge new">Selling price set ₹2 above buying price</span>
              <span v-else class="badge ok">Existing price kept</span>
            </td>
          </tr>
        </tbody>
      </table>
      <div class="actions"><button class="btn-primary" @click="reset">Upload another bill</button></div>
    </template>

    <p v-if="error" class="msg error">{{ error }}</p>
  </div>
</template>

<script>
import { apiFetch } from '../api.js'

export default {
  name: 'SupplierBillPanel',
  // Credentials are passed from the parent admin session and never stored in this component.
  props: {
    role: { type: String, required: true },
    password: { type: String, required: true },
  },
  emits: ['stock-updated'],
  // stage controls upload, review, and confirmation-result views in the template.
  data() {
    return {
      stage: 'upload',
      file: null,
      busy: false,
      error: null,
      stock: [],
      supplierName: '',
      invoiceNumber: '',
      billDate: '',
      warnings: [],
      alreadyRecorded: false,
      rows: [],
      result: [],
    };
  },
  methods: {
    // File selection and response decoding are shared by both request paths.
    onFile(event) {
      this.file = event.target.files[0] || null;
      this.error = null;
    },
    async readJson(res) {
      const text = await res.text();
      try { return text ? JSON.parse(text) : {}; } catch { return { detail: text }; }
    },
    async scan() {
      // Fetch stock options alongside OCR so the reviewer can map rows to existing items.
      if (!this.file) return;
      this.busy = true;
      this.error = null;
      try {
        const [stockRes, scanRes] = await Promise.all([
          apiFetch('/api/admin/stock', {
            headers: {
              'X-Admin-Role': this.role,
              'X-Admin-Password': this.password
            }
          }),
          apiFetch('/api/admin/supplier-bill/scan', { method: 'POST', body: this.buildScanForm() }),
        ]);
        const data = await this.readJson(scanRes);
        if (!scanRes.ok) throw new Error(data.detail || 'Bill scan failed.');
        this.stock = stockRes.ok ? await stockRes.json() : [];
        this.supplierName = data.supplier_name || '';
        this.invoiceNumber = data.invoice_number || '';
        this.billDate = data.bill_date || '';
        this.warnings = data.warnings || [];
        this.alreadyRecorded = !!data.already_recorded;
        this.rows = (data.items || []).map(item => ({
          item_name: item.item_name,
          quantity: item.quantity,
          unit_cost: item.unit_cost,
          gst_percentage: item.gst_percentage ?? null,
          godown_item_id: item.godown_item_id ?? null,
          warnings: item.warnings || [],
        }));
        this.stage = 'review';
      } catch (err) {
        this.error = err.message;
      } finally {
        this.busy = false;
      }
    },
    buildScanForm() {
      const form = new FormData();
      form.append('role', this.role);
      form.append('password', this.password);
      form.append('file', this.file);
      return form;
    },
    addRow() {
      this.rows.push({
        item_name: '',
        quantity: 1,
        unit_cost: 0,
        gst_percentage: null,
        godown_item_id: null,
        warnings: [],
      });
    },
    // Validate edits client-side before sending a bill that will alter inventory.
    needsQuantityReview(row) {
      return !Number.isInteger(row.quantity) || row.quantity <= 0 || row.quantity > 1000000;
    },
    async confirm() {
      this.error = null;
      if (!this.supplierName.trim() || !this.invoiceNumber.trim()) {
        this.error = 'Supplier name and invoice number are required.';
        return;
      }
      if (this.rows.some(r => !r.item_name.trim())) {
        this.error = 'Every row needs an item name.';
        return;
      }
      if (this.rows.some(this.needsQuantityReview)) {
        this.error = 'Enter a valid whole-number quantity from 1 to 1,000,000 for every row before confirming.';
        return;
      }
      this.busy = true;
      try {
        const res = await apiFetch('/api/admin/supplier-bill/confirm', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            role: this.role,
            password: this.password,
            supplier_name: this.supplierName,
            invoice_number: this.invoiceNumber,
            bill_date: this.billDate || null,
            items: this.rows.map(r => ({
              item_name: r.item_name,
              quantity: r.quantity,
              unit_cost: Number(r.unit_cost) || 0,
              gst_percentage: r.gst_percentage === '' || r.gst_percentage == null
                ? null
                : Number(r.gst_percentage),
              godown_item_id: r.godown_item_id,
            })),
          }),
        });
        const data = await this.readJson(res);
        if (!res.ok) throw new Error(data.detail || 'Failed to update the godown.');
        this.result = data.items || [];
        this.stage = 'done';
        this.$emit('stock-updated');
      } catch (err) {
        this.error = err.message;
      } finally {
        this.busy = false;
      }
    },
    // Return to upload state after completion or cancellation without mutating stock.
    reset() {
      this.stage = 'upload';
      this.file = null;
      this.rows = [];
      this.warnings = [];
      this.error = null;
      this.alreadyRecorded = false;
    },
  },
};
</script>

<style scoped>
/* Upload controls, invoice metadata fields, and the editable review table. */
.section-desc { font-size: 0.85rem; color: #94a3b8; margin: 6px 0 16px; }
.upload-box { display: flex; gap: 12px; align-items: center; }
.upload-box input[type=file] { color: #cbd5e1; }
.meta-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; margin-bottom: 16px; }
.field { display: flex; flex-direction: column; gap: 6px; }
.field label { font-size: 0.85rem; color: #cbd5e1; font-weight: 500; }
.field input, .styled-table input, .styled-table select {
  padding: 8px; background: #1e293b; border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; color: #fff;
}
.styled-table { width: 100%; border-collapse: collapse; margin-top: 10px; }
.styled-table th, .styled-table td { padding: 10px; border-bottom: 1px solid rgba(255,255,255,0.1); text-align: left; vertical-align: top; }
.styled-table th { color: #94a3b8; font-size: 0.85rem; }
.wide { width: 100%; min-width: 180px; }
.narrow { width: 90px; }
.styled-table select { max-width: 240px; }
.badge { padding: 4px 8px; border-radius: 4px; font-size: 0.75rem; color: #fff; display: inline-block; }
.badge.ok { background: #16a34a; }
.badge.new { background: #d97706; }
.badge.review { background: #b45309; margin-top: 4px; }
.row-warn { color: #fbbf24; font-size: 0.75rem; margin-top: 4px; }
/* Status colors distinguish errors, OCR warnings, and successful stock updates. */
.msg { margin: 10px 0; font-size: 0.9rem; }
.msg.error { color: #ef4444; }
.msg.warn { color: #fbbf24; }
.msg.ok { color: #4ade80; }
.actions { display: flex; gap: 10px; justify-content: flex-end; margin-top: 16px; }
.btn-primary { background: #2563eb; color: #fff; padding: 10px 20px; border: none; border-radius: 8px; cursor: pointer; font-weight: 600; }
.btn-success { background: #16a34a; color: #fff; padding: 10px 20px; border: none; border-radius: 8px; cursor: pointer; font-weight: 600; }
.btn-secondary { background: transparent; color: #cbd5e1; padding: 10px 16px; border: 1px solid rgba(255,255,255,0.2); border-radius: 8px; cursor: pointer; }
.btn-danger { background: #dc2626; color: #fff; padding: 6px 12px; border: none; border-radius: 6px; cursor: pointer; }
button:disabled { opacity: 0.5; cursor: not-allowed; }
</style>

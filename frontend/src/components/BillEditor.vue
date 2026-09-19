<template>
  <div class="card">
    <h2>Review & Edit Bill Items</h2>
    <div class="customer-info">
      <label>Customer Name:</label>
      <input v-model="customerName" placeholder="Enter customer name" />
    </div>

    <table class="item-table" v-if="items.length > 0">
      <thead>
        <tr>
          <th>Item Name</th>
          <th>Quantity</th>
          <th>Price</th>
          <th>Total</th>
          <th>Action</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(item, index) in items" :key="index">
          <td><input v-model="item.item" /></td>
          <td><input type="number" v-model.number="item.quantity" min="1" /></td>
          <td><input type="number" v-model.number="item.price" step="0.01" /></td>
          <td>{{ (item.quantity * item.price).toFixed(2) }}</td>
          <td><button class="btn-danger" @click="removeItem(index)">Remove</button></td>
        </tr>
      </tbody>
    </table>
    <div v-else>
      <p>No items added. Add items manually below or scan an invoice slip.</p>
    </div>

    <div class="actions">
      <button @click="addItem">Add Row</button>
      <button class="btn-primary" :disabled="items.length === 0 || loading" @click="finalizeOrder">
        {{ loading ? 'Saving Order...' : 'Finalize & Save Order' }}
      </button>
    </div>

    <div v-if="error" class="error-msg">{{ error }}</div>
  </div>
</template>

<script>
export default {
  name: 'BillEditor',
  props: {
    scannedData: {
      type: Array,
      default: () => []
    }
  },
  emits: ['order-finalized'],
  data() {
    return {
      customerName: 'Walk-in Customer',
      items: [...this.scannedData],
      loading: false,
      error: null
    }
  },
  watch: {
    scannedData: {
      handler(newVal) {
        this.items = [...newVal];
      },
      deep: true
    }
  },
  methods: {
    addItem() {
      this.items.push({ item: '', quantity: 1, price: 0.0 });
    },
    removeItem(index) {
      this.items.splice(index, 1);
    },
    async finalizeOrder() {
      if (!this.customerName.trim()) {
        this.error = 'Customer name is required';
        return;
      }

      this.loading = true;
      this.error = null;

      const payload = {
        customer_name: this.customerName,
        items: this.items
      };

      try {
        const response = await fetch('/api/order/finalize', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        });

        if (!response.ok) {
          throw new Error('Failed to finalize order');
        }

        alert('Order successfully saved and godown stock updated!');
        this.$emit('order-finalized');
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
.customer-info {
  margin-bottom: 20px;
}
.item-table {
  width: 100%;
  border-collapse: collapse;
  margin-bottom: 20px;
}
.item-table th, .item-table td {
  border: 1px solid #ddd;
  padding: 8px;
  text-align: left;
}
.actions {
  display: flex;
  gap: 10px;
}
button {
  padding: 8px 15px;
  border-radius: 4px;
  cursor: pointer;
  border: 1px solid #ccc;
}
.btn-primary {
  background: #007bff;
  color: white;
  border: none;
}
.btn-danger {
  background: #dc3545;
  color: white;
  border: none;
}
.error-msg {
  color: red;
  margin-top: 10px;
}
</style>
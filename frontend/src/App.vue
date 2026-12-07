<template>
  <div class="app-shell" :class="`theme-${currentTab}`">
    <!-- Global brand and navigation switch between customer and admin workflows. -->
    <header class="navbar">
      <div class="brand">
        <div class="logo" aria-hidden="true"><span></span><span></span><span></span><span></span></div>
        <div>
          <span class="brand-eyebrow">BILLING · INVENTORY · ORDERS</span>
          <h2>Smart<span>Flow.</span></h2>
          <span class="subtitle">Billing & inventory ERP</span>
        </div>
      </div>
      <nav class="nav-pills" aria-label="Main navigation">
        <button :class="{ active: currentTab === 'customer' }" :aria-current="currentTab === 'customer' ? 'page' : null" @click="currentTab = 'customer'">
          <span class="nav-icon" aria-hidden="true">✦</span><span>Customer Kiosk<small>Orders & OCR</small></span>
        </button>
        <button :class="{ active: currentTab === 'admin' }" :aria-current="currentTab === 'admin' ? 'page' : null" @click="openAdmin">
          <span class="nav-icon" aria-hidden="true">◇</span><span>Admin & Inventory<small>Manage your business</small></span>
        </button>
      </nav>
      <div class="header-note"><span>✳</span> BILLING & INVENTORY WORKSPACE</div>
    </header>

    <main class="viewport">
      <!-- The intro and ribbon orient users to the active workspace and its steps. -->
      <section class="workspace-intro" :class="`intro-${currentTab}`">
        <div class="intro-copy">
          <div class="intro-kicker"><span>✳</span> BILLING & INVENTORY ERP</div>
          <Transition name="intro-slide" mode="out-in">
            <div :key="currentTab" class="intro-content">
              <template v-if="currentTab === 'customer'">
                <h1>From order<br /><em>to invoice.</em></h1>
                <p>Verify a customer, add order items, then review the bill.</p>
                <div class="intro-tags"><span>01 &nbsp; CUSTOMER</span><i></i><span>02 &nbsp; ORDER</span><i></i><span>03 &nbsp; BILLING</span></div>
              </template>
              <template v-else-if="currentTab === 'admin'">
                <h1>Inventory<br /><em>in focus.</em></h1>
                <p>Manage stock, supplier bills, customers and sales reports.</p>
                <div class="intro-tags"><span>INVENTORY</span><i></i><span>SUPPLIERS</span><i></i><span>REPORTS</span></div>
              </template>
            </div>
          </Transition>
        </div>
        <div class="intro-art" aria-hidden="true">
          <div class="art-orbit orbit-outer"></div><div class="art-orbit orbit-inner"></div>
          <div class="art-disk"><span>✳</span><small>BILLING &<br />INVENTORY</small></div>
          <div class="flow-card flow-card-one"><span>✦</span><div><small>{{ currentTab === 'admin' ? 'INVENTORY' : 'ORDER' }}</small><strong>{{ currentTab === 'admin' ? 'Stock catalog' : 'Customer details' }}</strong></div></div>
          <div class="flow-card flow-card-two"><span>↗</span><div><small>{{ currentTab === 'admin' ? 'REPORTS' : 'BILLING' }}</small><strong>{{ currentTab === 'admin' ? 'Sales insights' : 'Invoice review' }}</strong></div></div>
          <div class="art-star art-star-one">✳</div><div class="art-star art-star-two">✦</div>
        </div>
      </section>
      <div class="workflow-ribbon" aria-hidden="true">
        <div class="ribbon-label">WORKFLOW <span>↗</span></div>
        <div class="ribbon-window">
          <div class="ribbon-track">
            <div v-for="copy in 6" :key="copy" class="ribbon-group">
              <span v-for="label in currentTab === 'customer'
                ? ['Customer profiles', 'Order entry', 'OCR scan', 'Billing review', 'Email receipt']
                : ['Stock inventory', 'Supplier bills', 'Customer profiles', 'Audit history', 'Sales reports']" :key="label">
                <i>✳</i>{{ label }}
              </span>
            </div>
          </div>
        </div>
      </div>
      <div class="section-heading">
        <div>
          <span class="section-kicker">YOUR WORKSPACE <span>/</span> {{ currentTab === 'customer' ? 'CUSTOMER' : 'MANAGEMENT' }}</span>
          <h2>{{ currentTab === 'customer' ? 'Customer kiosk' : 'Business management' }}</h2>
        </div>
        <span class="section-side"><span>✳</span> {{ currentTab === 'customer' ? 'CUSTOMER ORDERS & BILLING' : 'INVENTORY & REPORTS' }}</span>
      </div>
      <!-- v-show keeps tabs mounted so entered details survive tab switches -->
      <CustomerKiosk ref="kiosk" v-show="currentTab === 'customer'" />
      <AdminDashboard v-show="currentTab === 'admin'" :active="currentTab === 'admin'" @close="currentTab = returnTab" />
    </main>
  </div>
</template>

<script>
import CustomerKiosk from './components/CustomerKiosk.vue'
import AdminDashboard from './components/AdminPanal.vue'

export default {
  name: 'App',
  components: { CustomerKiosk, AdminDashboard },
  // Keep the selected workspace at the root so navigation and page content stay synchronized.
  data() {
    return {
      currentTab: 'customer',
      returnTab: 'customer'
    }
  },
  methods: {
    // Remember where the user came from so closing admin returns to that tab.
    openAdmin() {
      if (this.currentTab !== 'admin') this.returnTab = this.currentTab
      this.currentTab = 'admin'
    }
  }
}
</script>

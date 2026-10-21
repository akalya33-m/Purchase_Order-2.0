<template>
  <div class="app-shell">
    <header class="navbar">
      <div class="brand">
        <div class="logo">⚡</div>
        <div>
          <h2>Smart Billing & Inventory</h2>
          <span class="subtitle">PaddleOCR + PostgreSQL Automation System</span>
        </div>
      </div>
      <nav class="nav-pills">
        <button :class="{ active: currentTab === 'customer' }" @click="currentTab = 'customer'">
          👤 Customer Kiosk & OCR
        </button>
        <button :class="{ active: currentTab === 'admin' }" @click="currentTab = 'admin'">
          🛡️ Admin & Inventory Control
        </button>
      </nav>
    </header>

    <main class="viewport">
      <!-- v-show keeps both tabs mounted so entered details survive tab switches -->
      <CustomerKiosk v-show="currentTab === 'customer'" />
      <AdminDashboard v-show="currentTab === 'admin'" :active="currentTab === 'admin'" />
    </main>
  </div>
</template>

<script>
import CustomerKiosk from './components/CustomerKiosk.vue'
import AdminDashboard from './components/AdminPanal.vue'

export default {
  name: 'App',
  components: { CustomerKiosk, AdminDashboard },
  data() {
    return {
      currentTab: 'customer'
    }
  }
}
</script>

<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

* { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Inter', sans-serif; }
body { background: #0f172a; color: #f8fafc; min-height: 100vh; }
.app-shell { max-width: 1300px; margin: 0 auto; padding: 24px; }
.navbar {
  display: flex; justify-content: space-between; align-items: center;
  background: rgba(30, 41, 59, 0.7); backdrop-filter: blur(12px);
  border: 1px solid rgba(255,255,255,0.1); padding: 16px 28px; border-radius: 16px; margin-bottom: 28px;
}
.brand { display: flex; align-items: center; gap: 14px; }
.logo { font-size: 24px; background: #3b82f6; width: 44px; height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 12px; }
.brand h2 { font-size: 1.2rem; font-weight: 700; }
.subtitle { font-size: 0.8rem; color: #94a3b8; }
.nav-pills { display: flex; gap: 10px; }
.nav-pills button {
  padding: 10px 20px; background: transparent; border: 1px solid rgba(255,255,255,0.1);
  color: #94a3b8; border-radius: 10px; font-weight: 600; cursor: pointer; transition: all 0.2s;
}
.nav-pills button.active { background: #2563eb; color: #fff; border-color: #3b82f6; box-shadow: 0 4px 12px rgba(37,99,235,0.3); }
.card-glass { background: rgba(30, 41, 59, 0.6); border: 1px solid rgba(255,255,255,0.08); border-radius: 16px; padding: 28px; }
</style>
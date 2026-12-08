// Load the shared visual system, then mount the Vue application into index.html.
import { createApp } from 'vue'
import './style.css'
import App from './App.vue'

createApp(App).mount('#app')

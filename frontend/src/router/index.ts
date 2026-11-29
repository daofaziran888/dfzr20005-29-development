import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import CarrierEvidenceView from '@/views/CarrierEvidenceView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/evidence', name: 'carrier-evidence', component: CarrierEvidenceView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router

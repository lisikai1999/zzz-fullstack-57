import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/', redirect: '/packages' },
  { path: '/packages', name: 'packages', component: () => import('../views/PackagesView.vue') },
  { path: '/resolver', name: 'resolver', component: () => import('../views/ResolverView.vue') },
  { path: '/upgrade', name: 'upgrade', component: () => import('../views/UpgradeView.vue') },
]

export default createRouter({
  history: createWebHistory(),
  routes,
})

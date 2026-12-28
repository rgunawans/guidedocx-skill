export const routes = [
  { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue') },
  {
    path: '/assets',
    component: AssetLayout,
    meta: { requiresAuth: true },
    children: [
      { path: '', component: () => import('@/views/AssetList.vue') },
      { path: ':id', component: () => import('@/views/AssetDetail.vue'), meta: { roles: ['auditor', 'admin'] } },
    ],
  },
];

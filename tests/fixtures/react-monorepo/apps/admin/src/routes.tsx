export const routes = [
  { path: "/", element: <Home />, children: [{ path: "audit", element: <AuditPage /> }] },
];

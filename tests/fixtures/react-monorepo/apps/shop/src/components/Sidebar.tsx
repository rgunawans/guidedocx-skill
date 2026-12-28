const menu = [
  { label: "Orders", to: "/orders" },
  { label: "Administration", children: [{ label: "Shop Settings", to: "/settings", roles: ["manager"] }] },
];
export const Sidebar = () => <nav>{menu.map((m) => <NavLink to={m.to}>{m.label}</NavLink>)}</nav>;

import { Route, Routes } from "react-router-dom";

export function App() {
  const [user, setUser] = useState<User | null>(null);
  return (
    <Routes>
      <Route path="/login" element={<LoginPage onDone={(u) => setUser(u)} />} />
      <Route path="/" element={<Layout />}>
        <Route index element={<OrdersPage />} />
        <Route path="orders" element={<OrdersPage />} />
        <Route path="orders/:id" element={<OrderDetailPage />} />
        <Route path="settings" element={<ProtectedRoute roles={["manager"]}><SettingsPage /></ProtectedRoute>} />
      </Route>
    </Routes>
  );
}

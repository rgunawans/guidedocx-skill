export default function OrdersPage() {
  const { user } = useAuth();
  return (
    <section>
      <h1>Orders</h1>
      <input placeholder="Search order number" />
      <button onClick={() => reload()}>{loading ? "Loading..." : "Refresh"}</button>
      {user.role === "manager" && <button>Cancel Order</button>}
      {/* <button>Hidden Draft</button> */}
    </section>
  );
}

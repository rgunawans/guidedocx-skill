const schema = z.object({ name: z.string().min(1, "Shop name is required") });
export const SettingsPage = () => (
  <form onSubmit={save}>
    <h1>Shop Settings</h1>
    <label htmlFor="name">Shop Name</label>
    <input id="name" required />
    <button type="submit">{t("settings.save")}</button>
  </form>
);

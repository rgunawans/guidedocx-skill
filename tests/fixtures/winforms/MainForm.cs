public sealed partial class MainForm : Form
{
    private void AddExport()
    {
        var export = new Button { Text = "Export List", Width = 90 };
        MessageBox.Show(this, "Stock list exported.", "Export");
    }
}

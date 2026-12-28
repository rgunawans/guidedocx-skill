using InfrastructureMonitoring.Data;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;

public class CreateModel(MonitorStore store) : PageModel
{
    [BindProperty]
    public Server Server { get; set; } = new();

    public IActionResult OnPost()
    {
        if (store.Servers.Any(s => string.Equals(s.Name, Server.Name, StringComparison.OrdinalIgnoreCase)))
            ModelState.AddModelError("Server.Name", "This server name is already in use.");
        if (!ModelState.IsValid)
            return Page();
        store.Servers.Add(new Server { Name = Server.Name, Address = Server.Address });
        TempData["Message"] = "The server was added.";
        return RedirectToPage("/Servers/Index");
    }
}

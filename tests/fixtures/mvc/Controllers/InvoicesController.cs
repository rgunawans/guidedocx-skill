[Authorize]
public class InvoicesController : Controller
{
    public IActionResult Index() => View();

    [HttpGet]
    public IActionResult Create() => View();

    [HttpPost]
    [Authorize(Roles = "Finance")]
    public async Task<IActionResult> Create(Invoice invoice)
    {
        if (invoice.Total <= 0)
            ModelState.AddModelError("Total", "Total must be greater than zero.");
        TempData["Message"] = "Invoice saved.";
        return RedirectToAction("Index");
    }

    [HttpPost, Authorize(Roles = Roles.Admin)]
    public IActionResult Delete(int id) => RedirectToAction("Index");
}

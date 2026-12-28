[ApiController]
[Route("api/[controller]")]
public class RatesController : ControllerBase
{
    [HttpGet("{code}")]
    public ActionResult<decimal> Get(string code) => 1m;
}

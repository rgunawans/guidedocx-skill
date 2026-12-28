var builder = WebApplication.CreateBuilder(args);
builder.Services.AddRazorComponents().AddInteractiveServerComponents();
builder.Services.AddAuthentication("app").AddCookie("app");
builder.Services.AddAuthorization(options =>
    options.AddPolicy("CanExport", policy => policy.RequireClaim("permission", "reports.export")));
builder.Services.AddScoped<ParticipantService>();
var app = builder.Build();
app.MapRazorComponents<App>().AddInteractiveServerRenderMode();
app.Run();

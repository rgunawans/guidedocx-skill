using InfrastructureMonitoring.Data;
using Microsoft.AspNetCore.Authentication.Cookies;

var builder = WebApplication.CreateBuilder(args);
var password = builder.Configuration["MONITOR_DEMO_PASSWORD"]
    ?? throw new InvalidOperationException("MONITOR_DEMO_PASSWORD is not set.");

builder.Services.AddRazorPages(options =>
{
    options.Conventions.AuthorizeFolder("/");
    options.Conventions.AllowAnonymousToPage("/Login");
    options.Conventions.AuthorizeFolder("/Admin", "AdministratorOnly");
});
builder.Services.AddAuthorization(options =>
    options.AddPolicy("AdministratorOnly", policy => policy.RequireRole("Administrator")));
builder.Services.AddAuthentication(CookieAuthenticationDefaults.AuthenticationScheme)
    .AddCookie(options => options.LoginPath = options.AccessDeniedPath = "/Login");
builder.Services.AddSingleton(new MonitorStore(password));
builder.Services.AddHealthChecks();

var app = builder.Build();
app.UseStaticFiles();
app.UseAuthentication();
app.UseAuthorization();
app.MapRazorPages();
app.MapHealthChecks("/health").AllowAnonymous();
app.Run();

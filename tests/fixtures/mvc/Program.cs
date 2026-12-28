builder.Services.AddControllersWithViews();
builder.Services.AddRazorPages(options => options.Conventions.AuthorizeFolder("/Settings", "AdminOnly"));
builder.Services.AddAuthorization(o => o.AddPolicy("AdminOnly", p => p.RequireRole("Administrator")));
builder.Services.AddDefaultIdentity<IdentityUser>();

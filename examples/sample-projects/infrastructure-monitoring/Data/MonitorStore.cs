using System.ComponentModel.DataAnnotations;

namespace InfrastructureMonitoring.Data;

public class Server
{
    [Required(ErrorMessage = "Server name is required.")]
    [Display(Name = "Server Name")]
    public string Name { get; set; } = "";

    [Required(ErrorMessage = "Address is required.")]
    [Display(Name = "Address")]
    public string Address { get; set; } = "";

    public string Status { get; set; } = "Waiting";
}

public class Alert(string server, string text)
{
    public string Server { get; } = server;
    public string Text { get; } = text;
    public bool Acknowledged { get; set; }
}

public class Account(string name, string role)
{
    public string Name { get; } = name;
    public string Role { get; } = role;
    public bool Active { get; set; } = true;
}

/// <summary>Synthetic data in memory. Everything is lost when the application stops.</summary>
public class MonitorStore(string password)
{
    public List<Server> Servers { get; } =
    [
        new() { Name = "web-01", Address = "192.0.2.10", Status = "Online" },
        new() { Name = "web-02", Address = "192.0.2.11", Status = "Online" },
        new() { Name = "db-01", Address = "192.0.2.20", Status = "Offline" },
    ];

    public List<Alert> Alerts { get; } =
        [new("db-01", "No reply to the last three checks"), new("web-02", "Disk usage above 85%")];

    public List<Account> Accounts { get; } = [new("admin", "Administrator"), new("operator", "Operator")];

    public int CheckInterval { get; set; } = 60;

    public Account? SignIn(string? name, string? value) =>
        value == password ? Accounts.FirstOrDefault(a => a.Name == name && a.Active) : null;
}

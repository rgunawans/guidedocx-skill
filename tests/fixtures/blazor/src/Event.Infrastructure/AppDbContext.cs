public class AppDbContext : DbContext
{
    public DbSet<Participant> Participants => Set<Participant>();
    public DbSet<RolePermission> RolePermissions => Set<RolePermission>();
}

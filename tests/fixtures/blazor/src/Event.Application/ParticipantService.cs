public class ParticipantService(AppDbContext db, ICurrentUser user)
{
    public async Task SaveAsync(Participant participant)
    {
        // throw new ValidationException("Commented out rule");
        if (await db.Participants.AnyAsync(p => p.Email == participant.Email))
            throw new ValidationException("Email address is already registered.");
        db.Participants.Add(participant);
        await db.SaveChangesAsync();
    }

    public async Task DeleteAsync(int id)
    {
        if (!await user.HasPermissionAsync("participants.delete"))
            throw new UnauthorizedAccessException();
        await db.Participants.Where(p => p.Id == id && p.OrganizationId == user.OrganizationId).ExecuteDeleteAsync();
    }
}

"""Analysis files for tests/fixtures/blazor, as an agent would write them. Synthetic data only."""

WEB = "src/Event.Web/Components/"
LIST, EDIT = WEB + "Pages/Participants/ParticipantList.razor", WEB + "Pages/Participants/ParticipantEdit.razor"
MENU, SERVICE = WEB + "Layout/NavMenu.razor", "src/Event.Application/ParticipantService.cs"
MODEL = "src/Event.Domain/Participant.cs"


def label(text, file, kind="button"):
    return {"label": text, "type": kind, "file": file}


def evidence():
    return {"schema_version": 1, "features": [
        {"id": "FEATURE-001", "name": "Participant Management", "description": "List, add, and delete participant records",
         "status": "STATICALLY_IDENTIFIED", "routes": ["/participants", "/participants/new"], "navigation": ["Event Data > Participants"],
         "sources": [{"file": LIST, "symbol": "ParticipantList", "line_start": 1, "line_end": 30},
                     {"file": EDIT}, {"file": SERVICE, "symbol": "ParticipantService.SaveAsync", "line_start": 3, "line_end": 10}],
         "ui_elements": [label("Add Participant", LIST), label("Delete", LIST), label("Save Participant", EDIT),
                         label("Full Name", EDIT, "field"), label("Email Address", EDIT, "field")],
         "validations": [{"message": "Full name is required.", "side": "shared", "file": MODEL},
                         {"message": "Email address is already registered.", "side": "server", "file": SERVICE}],
         "messages": [{"message": "Participant deleted", "file": LIST}],
         "permissions": [{"level": "page", "file": LIST, "line_start": 2}, {"level": "operation", "file": SERVICE, "line_start": 14}],
         "runtime_evidence": [], "gaps": ["Which roles hold participants.delete is stored in the database"]},
        {"id": "FEATURE-002", "name": "QR Check-in", "description": "Check in a participant with a QR code", "status": "VERIFIED",
         "routes": ["/check-in"], "sources": [{"file": WEB + "Pages/CheckIn.razor"}], "ui_elements": [label("Scan QR Code", WEB + "Pages/CheckIn.razor")],
         "runtime_evidence": [{"method": "Browser Automation", "date": "2026-12-28", "observation": "The scan panel opened"}]},
        {"id": "FEATURE-003", "name": "Feedback", "description": "Menu item without a page", "status": "NEEDS_TEAM_VERIFICATION",
         "sources": [{"file": MENU, "line_start": 17}], "gaps": ["No page exists for the route feedback"]},
    ]}


def matrix():
    def cell(status, level=None, file=None, line=None, **more):
        found = {"status": status, **more}
        if file:
            found.update(basis="STATIC", sources=[{"file": file, "line_start": line, "level": level}])
        return found

    def rights(role, delete):
        return {"role": role, "menu": cell("CONFIRMED_ALLOW", "menu", MENU, 4), "page": cell("CONFIRMED_ALLOW", "page", LIST, 2),
                "operations": {"view": cell("CONFIRMED_ALLOW", "page", LIST, 2), "delete": delete},
                "data": cell("CONDITIONAL", "data", SERVICE, 16, condition="only participants of the user's own organization")}

    return {"schema_version": 1,
            "roles": [{"name": n, "sources": [{"file": MENU, "line_start": 4}]} for n in ("Superadmin", "Operator")],
            "features": [{"feature_id": "FEATURE-001", "permissions": [
                rights("Superadmin", cell("NEEDS_VERIFICATION")), rights("Operator", cell("NOT_IDENTIFIED"))]}]}


def screenshots():
    return {"schema_version": 1, "screenshots": [
        {"id": "SCREEN-001", "feature_id": "FEATURE-001", "title": "Participants", "route": "/participants", "filename": "01-participants.png",
         "final_url": "http://localhost:5000/participants", "captured_at": "2026-12-28T10:00:00", "viewport": {"width": 1280, "height": 800},
         "capture_method": "Browser Automation", "environment": "isolated copy", "authentication": "seeded test user", "data": "synthetic",
         "expected_text": ["Add Participant"], "visual_review": {"result": "OK"}},
        {"id": "SCREEN-002", "feature_id": "FEATURE-002", "title": "QR Check-in",
         "placeholder": {"reason": "No camera in the isolated environment", "description": "Capture the check-in page with the scan panel open."}},
    ]}


def outline():
    return {"schema_version": 1,
            "document": {"application_name": "Sample Event Management", "application_version": "2.4.1", "title": "User Guide", "revision": "1.0",
                         "date": "28 December 2026", "language": "English", "roles": ["Superadmin", "Operator"],
                         "history": [{"revision": "1.0", "date": "28 December 2026", "application_version": "2.4.1", "summary": "First edition", "author": "Documentation team"}]},
            "chapters": [
                {"title": "Introduction", "type": "introduction", "body": [{"type": "paragraph", "text": "This guide covers participant records and event check-in."}]},
                {"title": "Participants", "type": "features", "features": [
                    {"feature_id": "FEATURE-001", "purpose": "Keep the list of event participants up to date.", "access": "Superadmin or Operator",
                     "how_to_open": "In the menu, select **Event Data**, then **Participants**.",
                     "steps": ["Click **Add Participant**.", "Enter the **Full Name** and **Email Address**.", "Click **Save Participant**."],
                     "messages": [{"text": "Full name is required.", "meaning": "Enter a name, then save again."},
                                  {"text": "Email address is already registered.", "meaning": "Use another address or open the existing record."}],
                     "screenshots": ["SCREEN-001"]}]},
                {"title": "Check-in", "type": "features", "features": [
                    {"feature_id": "FEATURE-002", "purpose": "Record the arrival of a participant.", "steps": ["Select **QR Check-in**.", "Click **Scan QR Code**."],
                     "expected_result": "The scan panel opens.", "screenshots": ["SCREEN-002"]}]},
                {"title": "Access by Role", "type": "roles"},
            ],
            "excluded": [{"feature_id": "FEATURE-003", "reason": "The menu item has no page"}]}

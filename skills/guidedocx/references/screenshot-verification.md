# Screenshot Verification

Images go to `<workdir>/screenshots`, one record per image or placeholder goes to `<workdir>/analysis/screenshots.json`. The folder stays flat; the `status` field says which images may be used. Capture rules are in `SKILL.md` step 4 and `safety-policy.md`.

```json
{
  "schema_version": 1,
  "screenshots": [
    {
      "id": "SCREEN-001", "feature_id": "FEATURE-001", "title": "Participant list", "filename": "01-participants.png",
      "route": "/participants", "final_url": "http://localhost:5000/participants", "captured_at": "2026-12-28T10:00:00",
      "viewport": { "width": 1280, "height": 800 }, "capture_method": "Browser Automation", "environment": "isolated copy",
      "authentication": "seeded test user", "data": "synthetic", "expected_text": ["Add Participant"],
      "visual_review": { "result": "OK" }
    },
    {
      "id": "SCREEN-002", "feature_id": "FEATURE-002", "title": "QR Check-in",
      "placeholder": { "reason": "No camera in the isolated environment", "description": "Capture the check-in page with the scan panel open." }
    }
  ]
}
```

## Before and after each capture

1. Confirm that the intended page is open: wait for a label that only this page shows. HTTP 200 proves nothing; a sign-in page or an error page returns it too.
2. Save the visible text of the page as `<workdir>/screenshots/<id>.txt` (`innerText` in a browser, UI Automation text on the desktop) and the address in `final_url`. For desktop screens use the window title as `route`.
3. Open the image and look at it. Set `visual_review.result` to `OK` only when it shows the right screen in a usable state, with readable text and no real personal, confidential, or secret data. Otherwise write what is wrong.
4. Run `python SCRIPTS/check_analysis.py screenshots <workdir>`.

Set `"data": "synthetic"` only when every record on the screen was created for the capture. It allows emails and phone numbers that look real; passwords, tokens, and connection strings are always rejected.

## Result

| `status` | Meaning |
|---|---|
| `VERIFIED` | file, size, page, privacy, and duplicate checks passed, and the image was reviewed |
| `NEEDS_REVIEW` | the checks passed, but nobody looked at the image |
| `REJECTED` | a check failed; correct the cause and capture again |
| `PLACEHOLDER` | no image, with a reason and a description |

Only `VERIFIED` images and placeholders can be used, and each must belong to the feature it illustrates. An image that changes after the check is refused. The text checks cannot read text inside the image, so without the `.txt` file they are reported as not tested and step 3 is the only protection.

When a screen cannot be captured, or sensitive data cannot be removed, use a placeholder. Never mask by editing application records.

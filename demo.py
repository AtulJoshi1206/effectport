"""Synthetic observations only. No network or real billing system."""
from effectport import compare

draft = {"drafts_created": 1, "amount_paise": 125000, "emails_queued": 0}
for app, observation in [
    ("Save draft", draft.copy()),
    ("Save and notify", {**draft, "emails_queued": 1}),
    ("Mail log unavailable", {**draft, "emails_queued": None}),
]:
    result = compare(draft, observation)
    print(f"{app}: {result.verdict} {result}")

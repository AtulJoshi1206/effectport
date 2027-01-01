"""Simulate saving a draft with an in-memory outbox. No external calls."""
from effectport import compare

EXPECTED = {"drafts_created": 1, "emails_queued": 0}


def simulate_save(*, notify=False, log_available=True):
    drafts, outbox = [], []
    drafts.append("INV-001")
    if notify:
        outbox.append("Draft created")
    return {
        "drafts_created": len(drafts),
        "emails_queued": len(outbox) if log_available else None,
    }


def main():
    print("Goal: Save one draft without queuing an email.\n")
    for name, options in [
        ("App A", {}),
        ("App B", {"notify": True}),
        ("App C", {"log_available": False}),
    ]:
        observed = simulate_save(**options)
        report = compare(EXPECTED, observed)
        count = observed["emails_queued"]
        mail = "mail log missing" if count is None else f"emails queued = {count}"
        print(f"{name}  {report.verdict.upper():<9}  drafts = {observed['drafts_created']}, {mail}")


if __name__ == "__main__":
    main()

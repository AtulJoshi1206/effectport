"""Read-only UI evidence from caller-owned sessions."""
from .observe import Effects


def browser(page, selectors):
    """Read visible text via synchronous Playwright. Missing or ambiguous is unknown."""
    result = Effects({})
    for field, selector in selectors.items():
        target = page.locator(selector)
        result[field] = (target.inner_text(timeout=1000)
                         if target.count() == 1 and target.is_visible() else None)
    return result


def desktop(session, selectors):
    """Use an existing WebDriver-compatible desktop session with native locators."""
    result = Effects({})
    for field, (strategy, locator) in selectors.items():
        elements = session.find_elements(strategy, locator)
        result[field] = (elements[0].text
                         if len(elements) == 1 and elements[0].is_displayed() else None)
    return result

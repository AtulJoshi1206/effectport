"""Tasks carried out on Invoice Machine with real mouse and keyboard input.

These stand in for a person at the screen. They say what to press in this one
app. They do not name steps, describe effects or mention any other app.
"""


def type_into(page, label, text, role="textbox"):
    page.get_by_role(role, name=label, exact=True).first.click()
    page.keyboard.press("ControlOrMeta+a")
    page.keyboard.type(text)


def add_client(page, name, email):
    page.get_by_role("link", name="Clients", exact=True).click()
    page.get_by_role("link", name="New Client").first.click()
    type_into(page, "Business Name", name)
    type_into(page, "Email", email)
    page.get_by_role("button", name="Create Client").click()


def change_email(page, client, email):
    page.get_by_role("link", name="Clients", exact=True).click()
    page.get_by_role("main").get_by_role("textbox", name="Search", exact=True).click()
    page.keyboard.type(client)
    page.keyboard.press("Enter")
    page.get_by_role("link", name=f"Edit {client}", exact=True).click()
    type_into(page, "Email", email)
    page.get_by_role("button", name="Save Changes").click()


def delete_draft(page, number):
    page.get_by_role("link", name="Invoices", exact=True).click()
    page.get_by_role("link", name=f"#{number}").first.click()
    page.get_by_role("button", name="Delete").first.click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()


def create_draft(page, client, work, quantity, price):
    page.get_by_role("link", name="Invoices", exact=True).click()
    page.get_by_role("link", name="New Invoice").first.click()
    page.get_by_role("combobox", name="Client *").focus()
    page.keyboard.type(client)
    page.keyboard.press("Tab")
    type_into(page, "Description", work, "combobox")
    type_into(page, "Qty", quantity, "spinbutton")
    type_into(page, "Price", price, "spinbutton")
    page.get_by_role("button", name="Create Invoice").click()

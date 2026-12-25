"""Physical input through the production broker; DOM is used only to locate test controls."""

import json

import pytest

from cuanything.perturb import load_mapping


@pytest.mark.parametrize("variant", ["original", "renamed"])
def test_scored_solution_through_broker(screen, variant):
    hub, browser, input_, click, path = screen
    hub.load("sales-0002", variant)
    browser.run(lambda page: page.reload(wait_until="networkidle"))
    steps = [
        ("Opportunity update", {"id": "006xx000004ABC1", "stage_name": "On Hold"}),
        (
            "Note create",
            {
                "parent_id": "006xx000004ABC1",
                "title": "On hold",
                "body": "On Hold: open Medium priority Integration issue must be resolved first.",
            },
        ),
    ]
    if variant == "renamed":
        steps = [(title, load_mapping("sales-0002").apply(args)) for title, args in steps]
    click(lambda page: page.locator('[data-app="salesforce"]'))
    click(lambda page: page.get_by_role("tab", name="More actions", exact=True))
    for title, args in steps:
        click(lambda page: page.get_by_role("heading", name=title, exact=True))
        for name, value in args.items():
            click(lambda page: page.locator(f'#overlay [name="{name}"]'))
            input_("type", text=str(value))
        click(lambda page: page.locator("#overlay footer").get_by_role("button", name="Run", exact=True))
        # Submission is asynchronous; the next card is not actionable until its modal closes.
        browser.run(lambda page: page.locator("#overlay").wait_for(state="hidden"))
        click(lambda page: page.get_by_role("button", name="Close saved changes", exact=True))
    result = hub.need().evaluate()
    assert result["passed"] and result["partial_credit"] == 1
    assert result["actions_by_channel"] == {"gui": 2}
    assert hub.protected_gui
    journal = [json.loads(line) for line in (path / "inputs.jsonl").read_text().splitlines()]
    assert len(journal) >= 10 and all(row["ok"] for row in journal)
    (path / f"{variant}.png").write_bytes(browser.capture())


def test_search_results_survive_form_submission(screen):
    hub, browser, input_, click, path = screen
    hub.load("support-1494")
    browser.run(lambda page: page.reload(wait_until="networkidle"))
    click(lambda page: page.locator('[data-app="freshdesk"]'))
    click(lambda page: page.get_by_role("tab", name="Search", exact=True))
    click(lambda page: page.get_by_role("heading", name="Find contact", exact=True))
    click(lambda page: page.get_by_label("Email", exact=True))
    input_("type", text="mg1@test.com")
    click(lambda page: page.locator("#overlay footer").get_by_role("button", name="Search", exact=True))
    text = browser.run(lambda page: page.locator("#search-result").inner_text())
    assert "mg1@test.com" in text
    assert not browser.run(lambda page: page.locator("#overlay").is_visible())
    assert hub.need().log[-1]["ok"]
    (path / "search-result.png").write_bytes(browser.capture())


@pytest.mark.parametrize("shortcut", ["Control+a", "Meta+a"])
def test_portable_select_all_replaces_search(screen, shortcut):
    hub, browser, input_, click, path = screen
    click(lambda page: page.locator('[data-app="gmail"]'))
    click(lambda page: page.locator("#mail-search"))
    input_("type", text="old search")
    input_("key", keys=shortcut)
    input_("type", text="policy")
    assert browser.run(lambda page: page.locator("#mail-search").input_value()) == "policy"


def test_timestamp_units_are_consistent_in_mail(screen):
    hub, browser, input_, click, path = screen
    result = browser.run(
        lambda page: page.evaluate("""() => {
        const inputs = [1770200000, 1770200000000, "1770200000", "2026-02-04T10:13:20Z"];
        return {values: inputs.map(OS.dateValue), labels: inputs.map(v => OS.date(v))};
    }""")
    )
    assert len(set(result["values"])) == 1
    assert len(set(result["labels"])) == 1
    assert all("2026" in label and "1970" not in label for label in result["labels"])
    # Verify actual rendering of the corpus's Unix-second policy email.
    click(lambda page: page.locator('[data-app="gmail"]'))
    click(lambda page: page.locator("#mail-search"))
    input_("type", text="policy update")
    click(lambda page: page.get_by_role("button", name="Search", exact=True))
    click(lambda page: page.get_by_text("Updated: Stage advancement with open cases", exact=True).first)
    text = browser.run(lambda page: page.locator("#main").inner_text())
    assert "2026" in text and "1970" not in text

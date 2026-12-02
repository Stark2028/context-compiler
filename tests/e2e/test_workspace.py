import os

import pytest
from playwright.sync_api import expect, sync_playwright

BASE = os.getenv("CC_WEB_URL", "http://localhost:3000")


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        executable = os.getenv("CC_CHROMIUM_PATH")
        instance = playwright.chromium.launch(executable_path=executable or None)
        yield instance
        instance.close()


def test_upload_compile_export_and_recovery(browser):
    page = browser.new_page(viewport={"width": 1440, "height": 960}, accept_downloads=True)
    try:
        assert page.goto(f"{BASE}/workspace").ok
        upload = page.get_by_role("button", name="Upload documents")
        expect(upload).to_be_enabled(timeout=12000)
        page.get_by_label("Document files").set_input_files({
            "name": "release-notes.md",
            "mimeType": "text/markdown",
            "buffer": (
                b"# Release notes\n\n## Rollback\n\n"
                b"Roll back production changes to v2.3.4 if health checks fail.\n\n"
                b"## Supplies\n\nThe breakroom stocks tea and coffee.\n"
            ),
        })
        expect(page.get_by_role("status").filter(has_text="release-notes.md imported")).to_be_visible(timeout=12000)
        page.get_by_role("textbox", name="Task", exact=True).fill("Which production rollback version applies when health checks fail?")
        page.get_by_role("button", name="Compile context", exact=True).click()
        expect(page.get_by_text("v2.3.4", exact=False).first).to_be_visible(timeout=12000)
        expect(page.get_by_role("heading", name="Token analytics")).to_be_visible()
        expect(page.get_by_role("meter", name="Budget utilization")).to_be_visible()
        evidence = page.get_by_role("article").filter(has_text="Supplies")
        evidence.get_by_role("button", name="Expand section").click()
        expect(evidence.get_by_text("The breakroom stocks tea and coffee.", exact=True)).to_be_visible()
        with page.expect_download() as saved:
            page.get_by_role("button", name="Download Markdown").click()
        assert saved.value.suggested_filename == "compiled-context.md"
        page.get_by_role("button", name="Compare in Prove").click()
        expect(page.get_by_role("textbox", name="Task", exact=True)).to_have_value(
            "Which production rollback version applies when health checks fail?"
        )
    finally:
        page.close()


def test_demo_navigation_and_mobile_layout(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    try:
        assert page.goto(BASE).ok
        expect(page.get_by_role("heading", name="Give agents the context they need.")).to_be_visible()
        page.get_by_role("link", name="Run the handbook demo").click()
        expect(page.get_by_role("meter", name="Budget utilization")).to_be_visible(timeout=15000)
        expect(page.locator(".output pre")).to_contain_text("Deployment failure and rollback")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.get_by_role("link", name="Evaluations", exact=True).click()
        expect(page.get_by_role("heading", name="Evidence completion by budget")).to_be_visible(timeout=10000)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    finally:
        page.close()


@pytest.mark.skipif(not os.getenv("CC_E2E_OPERATOR_TOKEN"), reason="Requires the loopback model stub for paid routes.")
def test_model_unlock_agent_and_prove(browser):
    page = browser.new_page(viewport={"width": 1440, "height": 960})
    try:
        assert page.goto(f"{BASE}/workspace?demo=1").ok
        page.get_by_role("button", name="Run in Agent").click()
        start = page.get_by_role("button", name="Run agent", exact=True)
        expect(start).to_be_disabled()
        page.get_by_label("Operator access token").fill(os.environ["CC_E2E_OPERATOR_TOKEN"])
        page.get_by_role("button", name="Unlock model access").click()
        expect(start).to_be_enabled()
        start.click()
        expect(page.get_by_role("status").filter(has_text="complete")).to_be_visible(timeout=15000)
        expect(page.get_by_role("heading", name="Grounded answer")).to_be_visible()
        page.get_by_text("Supporting excerpt", exact=True).click()
        expect(page.get_by_text("Pass the automated secret scan.", exact=True)).to_be_visible()
        page.get_by_role("link", name="Prove", exact=True).click()
        page.get_by_role("button", name="Run comparison").click()
        expect(page.get_by_role("heading", name="Full context", exact=True)).to_be_visible(timeout=15000)
        expect(page.get_by_role("heading", name="Compiled context", exact=True)).to_be_visible()
    finally:
        page.close()

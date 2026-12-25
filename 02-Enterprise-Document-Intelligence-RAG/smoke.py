"""Run while start.cmd is active. Uses an isolated browser context."""

from playwright.sync_api import sync_playwright
import json, os
from pathlib import Path

codes = json.loads((Path(os.getenv("FOLIO_DATA", "data")) / "codes.json").read_text())
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="msedge", headless=True)
    page = browser.new_page()
    page.set_default_timeout(30000)
    page.on("response", lambda r: print(r.status, r.url))
    page.goto("http://127.0.0.1:8766")
    for user in ["Ada", "Ben"]:
        page.fill("#code", codes[user])
        page.click("#login button")
        page.wait_for_selector("#workspace")
        assert page.inner_text("#who") == user
        if user == "Ada":
            page.click("#examples button:first-child")
            page.wait_for_selector("#answer")
            if os.getenv("EXPECT_QWEN"):
                assert "Qwen CPU" in page.inner_text("#answer")
                assert "generated tokens" in page.inner_text("#answer")
            print(page.inner_text("#answer"))
            assert "35 days" in page.inner_text(
                "#answer"
            ) and "p. 3" in page.inner_text("#answer")
            page.click("#examples button:last-child")
            page.get_by_text("Insufficient evidence", exact=False).first.wait_for()
            print("Refusal passed")
            if os.getenv("FOLIO_DATA") == "data/smoke":
                page.set_input_files(
                    "#file",
                    dict(
                        name="Meteor.txt",
                        mimeType="text/plain",
                        buffer=b"Meteor shipping starts Tuesday.",
                    ),
                )
                page.get_by_text("Meteor.txt", exact=True).first.wait_for()
                page.fill("#q", "Meteor shipping?")
                page.click("#run")
                page.locator("#answer p").filter(has_text="Tuesday").wait_for()
                print("Private upload passed")
        else:
            assert "Meteor" not in page.inner_text("#docs")
            assert "Meteor" not in page.inner_text("#recent")
        page.click("#exit")
        page.wait_for_selector("#login")
    print("Both sessions passed")
    browser.close()

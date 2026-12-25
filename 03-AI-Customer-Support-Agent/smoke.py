"""Run against start.cmd with local Edge and optional Playwright."""

import sys

from playwright.sync_api import expect, sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge", headless=True)
    page = browser.new_page(viewport={"width": 1366, "height": 850})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    ai = "--ai" in sys.argv
    page.goto("http://127.0.0.1:8768/" if ai else "http://127.0.0.1:8767/")
    expect.set_options(timeout=20000)
    if ai:
        expect(page.locator("#metrics")).to_contain_text("Qwen hybrid")
        page.locator("#text").fill("locate my parcel 4101")
        page.locator("#send").click()
        expect(page.locator("#thread")).to_contain_text("Canvas satchel")
        expect(page.locator("#trace")).to_contain_text("qwen-cpu")
    expect(page.locator("#state")).to_have_text("Ready")
    page.locator("#text").fill("refund")
    page.locator("#send").click()
    expect(page.locator("#state")).to_contain_text("Need order")
    page.locator("#orders button").first.click()
    expect(page.locator("#count")).to_have_text("1 pending")
    page.get_by_role("button", name="Approve", exact=True).click()
    expect(page.locator("#actions")).to_contain_text("APPROVED")
    page.reload()
    expect(page.locator("#actions")).to_contain_text("APPROVED")
    page.locator("#owner").select_option("Dev")
    page.locator("#create").click()
    expect(page.locator("#orders")).to_contain_text("5101")
    page.get_by_text("Reset profile", exact=True).click()
    page.get_by_role("button", name="Reject", exact=True).click()
    expect(page.locator("#actions")).to_contain_text("REJECTED")
    page.set_viewport_size({"width": 390, "height": 844})
    page.get_by_text("Open a ticket", exact=True).click()
    expect(page.locator("#actions")).to_contain_text("DRAFT")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not errors, errors
    print("Edge smoke passed")
    browser.close()

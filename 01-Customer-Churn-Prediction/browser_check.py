from playwright.sync_api import sync_playwright

with sync_playwright() as runner:
    browser = runner.chromium.launch(channel="msedge")
    page = browser.new_page()
    page.goto("http://127.0.0.1:8765")
    page.wait_for_selector("input")
    print(page.locator("header").inner_text())
    assert page.locator("tbody tr").count() == 4
    for value in ["0", "1"]:
        page.locator("[name=complains]").fill(value)
        with page.expect_response("**/predict") as response:
            page.locator("button").click()
        assert response.value.ok
        score = response.value.json()["score"]
        page.wait_for_function("s => document.querySelector('output').textContent.startsWith((100*s).toFixed(1)+'%')", arg=score)
        print(page.locator("output").inner_text().encode())
    browser.close()

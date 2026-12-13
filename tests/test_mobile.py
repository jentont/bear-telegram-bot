"""Optional browser smoke test. Serve the production build and set QA_WEB_URL."""

import os
import pytest


@pytest.mark.skipif(not os.getenv("QA_WEB_URL"), reason="frontend test server required")
@pytest.mark.parametrize('viewport', [(360, 800), (390, 844), (430, 932)])
def test_wheel_and_server_sector(viewport):
    from playwright.sync_api import sync_playwright
    from datetime import datetime, timezone

    sectors = [
        {"title": f"Подарок {i}", "weight": i + 1, "kind": "demo", "art": "standard_heart"}
        for i in range(12)
    ]
    sectors[0] = {"title": "Без приза", "weight": 12, "kind": "empty"}
    target = 0
    profile = dict(
        name="Тест",
        admin=False,
        private=True,
        theme=False,
        ref="https://t.me/example",
        support="/paysupport",
        streak=1,
        balance=1,
        friends=0,
        claimed=None,
        marketing=False,
        channel=None,
        next_bonus=None,
        server_time=datetime.now(timezone.utc).isoformat(),
        history=[],
        promotions=[],
        payments=[],
        reminders=False,
        tasks=[],
        activities=[],
        referral_target=3,
        referral_reward=1,
        wheel={"id": 1, "sectors": sectors},
    )
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("QA_BROWSER") or None)
        page = browser.new_page(viewport={"width": viewport[0], "height": viewport[1]}, reduced_motion="no-preference" if viewport[0] == 390 else "reduce")
        page.route(
            "https://telegram.org/**",
            lambda r: r.fulfill(
                body="window.Telegram={WebApp:{initData:'fixture',ready(){},expand(){}}}"
            ),
        )

        spin_requests = []

        def mock(route):
            url = route.request.url
            data = {"token": "test"} if url.endswith("login") else profile
            if "/spin/" in url:
                spin_requests.append(url)
                data = dict(
                    sector=target, sectors=sectors, prize=sectors[target], status="complete"
                )
            route.fulfill(json=data)

        page.route("**/api/**", mock)
        page.goto(os.environ["QA_WEB_URL"])
        page.get_by_role("navigation").get_by_text("Подарки").click()
        page.locator(".catalog button").first.click()
        page.get_by_role("button", name="К подаркам").click()
        page.get_by_role("navigation").get_by_text("Друзья").click()
        assert page.get_by_text("Подтверждено").is_visible()
        page.get_by_role("navigation").get_by_text("Главная").click()
        page.locator(".feature").click()
        page.locator(".dial").wait_for()
        assert page.locator("[data-sector]").count() == 24
        assert page.get_by_role("heading", name="Крути колесо").is_visible()
        assert page.get_by_role("heading", name="Возможные призы").is_visible()
        assert page.get_by_role("heading", name="Серия").is_visible()
        assert page.get_by_role("button", name="Крутить · 1").is_visible()
        assert page.get_by_role("navigation").is_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        targets = [7] if viewport[0] == 390 else range(len(sectors))
        for target in targets:
            prize = sectors[target]
            if viewport[0] == 390 or target == 0:
                dial = page.locator(".dial").bounding_box()
                x = dial["x"] + dial["width"] / 2
                y = dial["y"] + dial["height"] / 2
                radius = dial["width"] * .35
                if viewport[0] == 390:
                    page.mouse.click(x + radius, y)
                    assert not spin_requests
                    page.mouse.move(x + radius, y)
                    page.mouse.down()
                    page.mouse.move(x + radius * .7, y + radius * .7, steps=5)
                    page.mouse.move(x, y + radius, steps=5)
                    page.mouse.up()
                else:
                    cdp = page.context.new_cdp_session(page)
                    for event, points in [
                        ("touchStart", [{"x": x + radius, "y": y}]),
                        ("touchMove", [{"x": x + radius * .7, "y": y + radius * .7}]),
                        ("touchMove", [{"x": x, "y": y + radius}]),
                        ("touchEnd", []),
                    ]:
                        cdp.send("Input.dispatchTouchEvent", {"type": event, "touchPoints": points})
            else:
                page.get_by_role("button", name="Крутить · 1").click()
            if viewport[0] == 390:
                page.wait_for_function("""() => document.querySelector("[data-wheel-rotor]").getAnimations().length > 0""")
            dialog = page.get_by_role("dialog")
            heading = "Поздравляем!" if target else prize["title"]
            dialog.get_by_role("heading", name=heading, exact=True).wait_for()
            mid = float(page.locator(f'[data-sector="{target}"]').first.get_attribute("data-mid"))
            angle = page.locator("[data-wheel-rotor]").evaluate("""
                el => {
                    const m = new DOMMatrix(getComputedStyle(el).transform);
                    return Math.atan2(m.b, m.a) * 180 / Math.PI;
                }
            """)
            assert (mid + angle) % 360 == pytest.approx(90, abs=.01)
            dialog.get_by_role("button", name="Продолжить" if target else "К колесу").click()
        assert len(spin_requests) == len(targets)
        browser.close()

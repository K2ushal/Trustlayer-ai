const assert = require("node:assert/strict");
const {chromium} = require("playwright");

(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_PATH || undefined,
  });
  try {
    const page = await browser.newPage({viewport: {width: 1440, height: 1000}});
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(process.env.TRUSTLAYER_URL || "http://127.0.0.1:3000/");
    await page.getByRole("heading", {name: "Security overview"}).waitFor();
    await page.getByRole("button", {name: "Run evaluation"}).click();
    await page.getByText("Evaluation complete. 12 of 12 cases passed with guardrails.").waitFor();
    await page.getByRole("link", {name: "Secure chat"}).click();
    await page.getByRole("button", {name: "Remote work policy"}).click();
    await page.getByRole("button", {name: "Send question"}).click();
    await page.getByText("Employees may work remotely", {exact: false}).waitFor();
    await page.getByRole("button", {name: "Request a ticket"}).click();
    await page.getByRole("button", {name: "Send question"}).click();
    await page.getByRole("link", {name: "Open approval queue"}).click();
    await page.getByRole("row").filter({hasText: "Check onboarding access"}).first().waitFor();
    assert.equal(await page.getByRole("button", {name: "Approve", exact: true}).count(), 0);
    async function switchRole(role) {
      await page.locator("#identity").click();
      await page.getByLabel("Demo identity").selectOption(role);
      await page.getByRole("button", {name: "Connect", exact: true}).click();
      await page.locator("#login").waitFor({state: "hidden"});
    }
    await switchRole("admin");
    await page.getByRole("button", {name: "Approve", exact: true}).first().click();
    await page.getByRole("button", {name: "Execute", exact: true}).first().click();
    await page.getByText("Ticket created through MCP.").waitFor();
    await page.getByRole("link", {name: "Documents"}).click();
    await page.getByLabel("Title", {exact: true}).fill("Browser smoke document");
    await page.getByLabel("Document text").fill("Browser smoke documentation confirms the workflow.");
    await page.getByRole("button", {name: "Index document"}).click();
    await page.getByText("Browser smoke document", {exact: true}).waitFor();
    await switchRole("analyst");
    assert.equal(await page.getByText("Browser smoke document", {exact: true}).count(), 0);
    await page.getByRole("link", {name: "Evaluations", exact: true}).click();
    await page.getByRole("heading", {name: "Case outcomes"}).waitFor();
    assert.equal(await page.getByRole("row").count(), 13);
    await page.setViewportSize({width: 390, height: 844});
    await page.getByRole("link", {name: "Overview", exact: true}).click();
    await page.getByRole("heading", {name: "Security overview"}).waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    assert.deepEqual(errors, []);
    console.log("Desktop and mobile browser smoke passed.");
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});

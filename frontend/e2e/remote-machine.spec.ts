import { expect, test, type Page } from "./fixtures";

const password = process.env.E2E_PASSWORD ?? "e2e-test-password";
// A real SSH and SFTP server that the Playwright config starts (backend/tests/ssh_stub_server.py).
const mockRemotePort = process.env.E2E_MOCK_REMOTE_PORT ?? "2222";
const certificateFolder = "/etc/letsencrypt/live/mock-remote.example";

async function signIn(page: Page) {
  await page.goto("/");
  await page.getByLabel("Username").fill("admin");
  await page.getByLabel("Admin password").fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Your certificates at a glance." })).toBeVisible();
}

async function addConnection(page: Page, name: string, port: string) {
  await page.goto("/#/settings/remote-connections");
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByLabel("Host", { exact: true }).fill("127.0.0.1");
  await page.getByLabel("SSH port").fill(port);
  await page.getByLabel("Username").fill("deploy");
  await page.getByLabel("Sign in with").selectOption("password");
  await page.getByLabel("Password", { exact: true }).fill("remote-password");
  await page.getByRole("button", { name: "Save remote connection" }).click();
  await expect(page.getByText(/Remote connection saved/).first()).toBeVisible();
  return page.locator("article").filter({ hasText: name });
}

async function removeConnection(page: Page, name: string) {
  await page.goto("/#/settings/remote-connections");
  const row = page.locator("article").filter({ hasText: name });
  // A test that failed before the connection was saved has nothing to remove, and must report
  // its own failure rather than hang here.
  if ((await row.count()) === 0) return;
  await row.getByRole("button", { name: `Delete ${name}` }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete connection" }).click();
  await expect(page.getByText("Remote connection removed.").first()).toBeVisible();
}

const cn = /CN:\s*mock-remote\.example/;

test("a remote machine is trusted and its certificate folders are browsed", async ({ page }) => {
  const name = "Mock OPNsense";
  await signIn(page);
  try {
    const row = await addConnection(page, name, mockRemotePort);
    await row.getByRole("button", { name: "Test connection" }).click();
    await expect(page.getByRole("alertdialog")).toContainText(`Trust the host key of ${name}?`);
    await page.getByRole("alertdialog").getByRole("button", { name: "Trust and connect" }).click();
    await expect(row.getByText("Host key trusted")).toBeVisible();

    await page.goto("/#/certificates/new");
    const form = page.locator("form", { hasText: "Add certificate" });
    await form.getByLabel("Certificate type").selectOption("remote");
    await form.getByLabel("Remote connection").selectOption({ label: name });
    await form.getByRole("button", { name: "Browse" }).first().click();

    // Browsing starts in the remote certificate directory and lists what the machine has there.
    const dialog = page.getByRole("dialog");
    const folder = dialog.getByRole("button", { name: "mock-remote.example" });
    await expect(folder).toBeVisible();
    await expect(dialog.getByRole("alert")).toBeHidden();
    // A folder that holds a certificate says whose it is, so one named with an id can be told apart.
    await expect(folder).toContainText(/CN:\s*mock-remote\.example/);
    await folder.click();
    const fullchain = dialog.getByRole("button", { name: "fullchain.pem" });
    await expect(fullchain).toContainText(/CN:\s*mock-remote\.example/);
    await expect(dialog.getByRole("button", { name: "cert.pem" })).toBeVisible();
    // A private key is not a certificate, so nothing is said about it.
    await expect(dialog.getByRole("button", { name: "privkey.pem" })).not.toContainText("CN");
    await fullchain.click();

    await expect(form.getByLabel("Certificate path on the remote machine")).toHaveValue(
      `${certificateFolder}/fullchain.pem`,
    );

    // The private key window is the same window, and opens in the folder of the certificate.
    await form.getByRole("button", { name: "Browse" }).nth(1).click();
    const keyDialog = page.getByRole("dialog");
    await expect(keyDialog).toContainText("Browse private key");
    await expect(keyDialog.getByRole("button", { name: "fullchain.pem" })).toContainText(cn);
    await keyDialog.getByRole("button", { name: "privkey.pem" }).click();
    await expect(form.getByLabel("Private key path on the remote machine")).toHaveValue(
      `${certificateFolder}/privkey.pem`,
    );
  } finally {
    await removeConnection(page, name);
  }
});

async function trustConnection(page: Page, name: string) {
  const row = await addConnection(page, name, mockRemotePort);
  await row.getByRole("button", { name: "Test connection" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Trust and connect" }).click();
  await expect(row.getByText("Host key trusted")).toBeVisible();
}

test("every browse window shows the CN of the folders that hold a certificate", async ({
  page,
}) => {
  const name = "Mock NAS";
  await signIn(page);
  try {
    await trustConnection(page, name);

    // The destination folder of a certificate that is copied to a remote machine.
    await page.goto("/#/certificates/new");
    const wizard = page.locator("form", { hasText: "Certificate type" }).first();
    await wizard.getByLabel("Certificate type").selectOption("remote");
    await wizard.getByLabel("Remote connection").selectOption({ label: name });
    await wizard.getByRole("button", { name: "Browse" }).click();
    await expect(
      page.getByRole("dialog").getByRole("button", { name: "mock-remote.example" }),
    ).toContainText(cn);
    await page.keyboard.press("Escape");

    // The folder to scan for existing certificates.
    await page.getByRole("button", { name: "Scan a folder for certificates" }).click();
    const scan = page.getByRole("dialog");
    await scan.getByLabel("Where the certificates are").selectOption("remote");
    await scan.getByLabel("Remote connection").selectOption({ label: name });
    await scan.getByRole("button", { name: "Browse" }).click();
    await expect(
      page.getByRole("dialog").last().getByRole("button", { name: "mock-remote.example" }),
    ).toContainText(cn);
    await page.keyboard.press("Escape");
    await page.keyboard.press("Escape");

    // The folder of a hook that runs on the remote machine.
    await page.goto("/#/hooks");
    await page.getByRole("button", { name: "New hook" }).first().click();
    const hook = page.getByRole("dialog");
    await hook.getByLabel("Where").selectOption({ label: name });
    await hook.getByRole("button", { name: "Browse" }).click();
    await expect(
      page.getByRole("dialog").last().getByRole("button", { name: "mock-remote.example" }),
    ).toContainText(cn);
  } finally {
    await removeConnection(page, name);
  }
});

test("a remote certificate and its key are only added, then renewal is set up from its page", async ({
  page,
}) => {
  const name = "Mock NAS renewal";
  await signIn(page);
  try {
    await trustConnection(page, name);
    await page.goto("/#/certificates/new");
    const form = page.locator("form", { hasText: "Add certificate" });
    await form.getByLabel("Label").fill("mock-remote.example");
    await form.getByLabel("Certificate type").selectOption("remote");
    await form.getByLabel("Remote connection").selectOption({ label: name });
    await form.getByRole("button", { name: "Browse" }).first().click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("button", { name: "mock-remote.example" }).click();
    await dialog.getByRole("button", { name: "fullchain.pem" }).click();
    // The key window opens in the folder of the certificate.
    await form.getByRole("button", { name: "Browse" }).nth(1).click();
    await dialog.getByRole("button", { name: "privkey.pem" }).click();
    await expect(form.getByLabel("Private key path on the remote machine")).toHaveValue(
      `${certificateFolder}/privkey.pem`,
    );

    // Adding only watches the certificate: nothing is issued and nothing is renewed.
    await expect(form.getByRole("button", { name: "Set up automatic renewal" })).toHaveCount(0);
    await form.getByRole("button", { name: "Add certificate", exact: true }).click();
    await expect(page.getByRole("link", { name: "mock-remote.example" })).toBeVisible();

    // Its page sets up renewal later, and the next page starts with the folder that was browsed
    // and the private key file it was added with.
    await page.getByRole("link", { name: "mock-remote.example" }).click();
    await expect(page.getByText(`${certificateFolder}/privkey.pem`)).toBeVisible();
    await page.getByRole("link", { name: "Set up automatic renewal" }).click();
    await expect(page.getByRole("heading", { name: "Set up automatic renewal" })).toBeVisible();
    await expect(page.getByLabel("Existing private key file")).toHaveValue(
      `${certificateFolder}/privkey.pem`,
    );
    await expect(page.getByLabel("Directory on the remote machine")).toHaveValue(certificateFolder);
    await expect(page.getByText("will replace the files in it")).toBeVisible();
  } finally {
    await page.goto("/#/certificates");
    const row = page.getByRole("row").filter({ hasText: "mock-remote.example" });
    if ((await row.count()) > 0) {
      await row.getByRole("link").first().click();
      await page.getByRole("button", { name: "Stop tracking" }).click();
      await page
        .getByRole("alertdialog")
        .getByRole("button", { name: /Stop tracking/ })
        .click();
      await expect(page).toHaveURL(/#\/certificates$/);
    }
    await removeConnection(page, name);
  }
});

test("a machine nothing answers on says which step failed", async ({ page }) => {
  const name = "Nothing listens here";
  await signIn(page);
  try {
    const row = await addConnection(page, name, "1");
    await row.getByRole("button", { name: "Test connection" }).click();
    await expect(
      page.getByText(/no connection to 127\.0\.0\.1 port 1 could be opened/),
    ).toBeVisible();
    await expect(row.getByText("Not tested yet")).toBeVisible();
  } finally {
    await removeConnection(page, name);
  }
});

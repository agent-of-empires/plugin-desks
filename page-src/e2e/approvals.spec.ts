import { test } from "@playwright/test";

// Feature-gated: the structured-session approval path needs a real ACP agent that
// emits request_permission. The rig's fake_claude does not yet produce one, so
// this case is skipped unless APPROVALS_E2E=1 is set and a real adapter is wired.
test.skip(!process.env.APPROVALS_E2E, "approvals e2e needs a real ACP agent (feature-gated)");

test("structured session approval shows on the card and Allow continues", async () => {
  // Placeholder for the feature-gated run; filled in once a real adapter is available.
});

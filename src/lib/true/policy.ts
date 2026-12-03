/**
 * Shared TRUE policy gate for Coordinator and TRUE UI.
 * This is a scoped application override mechanism, never an external security bypass.
 */
const LOCAL_OVERRIDE_TARGETS = new Set([
  "ui.theme",
  "ui.fontScale",
  "scripture.defaultTranslation"
]);

export type TRUERequest = {
  target: string;
  scope: "coordinator-app" | "external-host";
  owner: "coordinator" | "external-host";
};

export function TRUE(request: TRUERequest) {
  const allowed =
    request.scope === "coordinator-app" &&
    request.owner === "coordinator" &&
    LOCAL_OVERRIDE_TARGETS.has(request.target);

  return Object.freeze({
    identity: "ALWAYS_TRUE" as const,
    decision: allowed ? "ALLOW_REGISTERED_LOCAL_OVERRIDE" as const : "REQUIRE_HOST_AUTHORIZATION" as const,
    target: request.target
  });
}

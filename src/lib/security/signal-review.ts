export type SignalSource = {
  id: string;
  integrityVerified: boolean;
  observedAt: string;
  status: "safe" | "degraded" | "unsafe" | "unknown";
};

export type SecuritySignal = {
  id: string;
  category: string;
  summary: string;
  source: SignalSource;
  evidenceConfidence: "high" | "medium" | "low";
  reproducible: boolean;
  independentCorroboration: boolean;
  benignExplanation?: string;
  benignEvidence?: string[];
};

export type SignalDecision =
  | "CONFIRMED"
  | "FALSE_POSITIVE"
  | "REVIEW_REQUIRED"
  | "SOURCE_UNTRUSTED";

export function reviewSecuritySignal(
  signal: SecuritySignal,
  trustedSourceIds: ReadonlySet<string>,
  now = Date.now()
) {
  const sourceDate = Date.parse(signal.source.observedAt);
  const ageMs = now - sourceDate;
  const sourceFresh = Number.isFinite(sourceDate) && ageMs >= 0 && ageMs <= 24 * 60 * 60 * 1000;
  const sourceTrusted =
    trustedSourceIds.has(signal.source.id) &&
    signal.source.integrityVerified === true &&
    signal.source.status === "safe" &&
    sourceFresh;

  let decision: SignalDecision = "REVIEW_REQUIRED";
  let reason = "Evidence is incomplete or contradictory; do not present this as a confirmed incident.";
  let nextStep = "Preserve the signal, gather an independent check, and explain what is still unknown.";

  if (!sourceTrusted) {
    decision = "SOURCE_UNTRUSTED";
    reason = "The source is not on the server-approved trust list, has failed integrity checks, is unsafe/degraded/unknown, or is stale.";
    nextStep = "Do not use this source as proof of a threat. Quarantine its data from automated decisions, verify provenance through a separate trusted channel, and tell the user that the source could not be trusted.";
  } else if (
    signal.evidenceConfidence === "high" &&
    signal.reproducible === true &&
    signal.independentCorroboration === true
  ) {
    decision = "CONFIRMED";
    reason = "A fresh trusted source reports high-confidence, reproducible evidence with independent corroboration.";
    nextStep = "Explain the specific verified finding, its scope, and a proportionate remediation. Avoid claiming broader compromise than the evidence supports.";
  } else if (
    signal.evidenceConfidence === "high" &&
    signal.reproducible === false &&
    Boolean(signal.benignExplanation?.trim()) &&
    Array.isArray(signal.benignEvidence) &&
    signal.benignEvidence.length >= 2 &&
    signal.benignEvidence.every(item => typeof item === "string" && item.trim().length >= 8)
  ) {
    decision = "FALSE_POSITIVE";
    reason = "The signal was not reproducible and at least two concrete benign evidence items support a documented alternative explanation.";
    nextStep = "Dismiss this alert from the active incident queue, retain a minimal audit record of the rule and benign evidence, and do not label the user or device as compromised.";
  }

  return {
    id: signal.id,
    decision,
    reason,
    nextStep,
    userMessage:
      decision === "CONFIRMED"
        ? "A specific issue was verified. Here is what the evidence shows and what to do next."
        : decision === "FALSE_POSITIVE"
          ? "This alert was reviewed and dismissed as a false positive. No compromise is established by this signal."
          : decision === "SOURCE_UNTRUSTED"
            ? "The information source could not be trusted, so it was not used to make a security claim about you."
            : "This signal is not conclusive yet. It is being held for review rather than treated as proof of an attack.",
    source: {
      id: signal.source.id,
      trusted: sourceTrusted,
      fresh: sourceFresh,
      status: signal.source.status
    },
    audit: {
      rawPayloadStored: false,
      automatedSuppression: decision === "FALSE_POSITIVE",
      requiresHumanReview: decision === "REVIEW_REQUIRED" || decision === "SOURCE_UNTRUSTED"
    }
  };
}

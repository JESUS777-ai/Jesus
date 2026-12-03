export type OverrideKind = "class" | "function" | "variable" | "number" | "module" | "route";
export type OverrideRecord = {
  id: string;
  target: string;
  kind: OverrideKind;
  previousValue: unknown;
  nextValue: unknown;
  reason: string;
  actor: string;
  createdAt: string;
};
export type RegisteredTarget = {
  name: string;
  kind: OverrideKind;
  value: unknown;
  validate?: (candidate: unknown) => boolean;
  protected?: boolean;
};

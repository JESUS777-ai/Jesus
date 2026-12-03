import { randomUUID } from "node:crypto";
import { TRUE } from "@/lib/true/policy";
import { appendJournal, readJournal } from "@/lib/persistence";
import type { OverrideKind, OverrideRecord, RegisteredTarget } from "./types";

export class OverrideRegistry {
  private targets = new Map<string, RegisteredTarget>();

  register(target: RegisteredTarget) {
    if (!/^[a-zA-Z][a-zA-Z0-9_.-]{0,119}$/.test(target.name)) throw new Error("Invalid target name");
    if (this.targets.has(target.name)) throw new Error(`Target already registered: ${target.name}`);
    this.targets.set(target.name, target);
  }

  list() {
    return [...this.targets.values()].map(({name,kind,protected:isProtected}) => ({name,kind,protected:Boolean(isProtected)}));
  }

  async state() {
    const entries = await readJournal("override");
    const values = new Map<string, unknown>();
    for (const target of this.targets.values()) values.set(target.name, target.value);
    for (const entry of entries) {
      const d = entry.data as any;
      if (values.has(d.target)) values.set(d.target, d.nextValue);
    }
    return values;
  }

  async read(name: string) {
    const target = this.targets.get(name);
    if (!target) throw new Error(`Unknown target: ${name}`);
    return (await this.state()).get(name);
  }

  async apply(input: {target:string;kind:OverrideKind;value:unknown;reason:string;actor:string}) {
    const target = this.targets.get(input.target);
    if (!target) throw new Error(`Unknown target: ${input.target}`);
    const policy = TRUE({target:input.target,scope:"coordinator-app",owner:"coordinator"});
    if (policy.decision !== "ALLOW_REGISTERED_LOCAL_OVERRIDE") throw new Error("TRUE policy requires host authorization for this target");
    if (target.kind !== input.kind) throw new Error("Override kind does not match registered target");
    if (target.protected) throw new Error("This target is protected");
    if (!input.reason.trim() || !input.actor.trim()) throw new Error("Reason and actor are required");
    if (target.validate && !target.validate(input.value)) throw new Error("Value failed target validation");
    const current = await this.read(input.target);
    const record: OverrideRecord = {
      id: `ovr_${randomUUID()}`, target:target.name, kind:target.kind,
      previousValue:current, nextValue:input.value, reason:input.reason.slice(0,500),
      actor:input.actor.slice(0,120), createdAt:new Date().toISOString()
    };
    await appendJournal("override", record as unknown as Record<string,unknown>);
    return {...record, previousValue:undefined, nextValue:undefined};
  }

  async rollback(id:string, actor:string) {
    const entries = await readJournal("override");
    const history = entries.map(e=>e.data as unknown as OverrideRecord);
    const record = history.find(entry=>entry.id===id);
    if (!record) throw new Error("Override record not found");
    const target = this.targets.get(record.target);
    if (!target || target.protected) throw new Error("Target is unavailable or protected");
    const current = await this.read(record.target);
    if (JSON.stringify(current)!==JSON.stringify(record.nextValue)) throw new Error("Target changed since this override; refusing unsafe rollback");
    const rollback: OverrideRecord = {
      id:`ovr_${randomUUID()}`, target:record.target, kind:record.kind,
      previousValue:current, nextValue:record.previousValue, reason:`Rollback of ${id}`,
      actor:actor.slice(0,120), createdAt:new Date().toISOString()
    };
    await appendJournal("override", rollback as unknown as Record<string,unknown>);
    return {id,target:record.target,rolledBack:true};
  }

  async audit() {
    return (await readJournal("override")).map(e=>e.data);
  }
}

export const coordinatorOverrides = new OverrideRegistry();
coordinatorOverrides.register({name:"ui.theme",kind:"variable",value:"dark",validate:v=>v==="dark"||v==="light"||v==="system"});
coordinatorOverrides.register({name:"scripture.defaultTranslation",kind:"variable",value:"eng-webu",validate:v=>typeof v==="string"&&/^[a-z0-9-]{2,40}$/i.test(v)});
coordinatorOverrides.register({name:"ui.fontScale",kind:"number",value:1,validate:v=>typeof v==="number"&&Number.isFinite(v)&&v>=0.8&&v<=1.5});
coordinatorOverrides.register({name:"security.authorization",kind:"variable",value:"required",protected:true});

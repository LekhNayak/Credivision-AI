/** What goes on-chain (SDD 12.4). Nothing else ever may. */
export interface LedgerRecord {
  eventId: string;
  appRef: string;
  seq: number;
  eventType: string;
  eventHash: string;
  prevHash: string;
  occurredAt: string;
  schemaVersion: 1;
}

export interface AnchorReceipt {
  txId: string;
  existing: boolean;
}

export interface Health {
  ok: boolean;
  gateway: boolean;
  channel: string;
}

export interface Ledger {
  /** Resolves only after the record is committed. */
  anchor(record: LedgerRecord): Promise<AnchorReceipt>;
  get(eventId: string): Promise<LedgerRecord | null>;
  health(): Promise<Health>;
}

/** Fixed texts only, so an error can never repeat rejected content. */
export const PROBLEMS = {
  VALIDATION_ERROR: { status: 400, message: 'The record does not match the contract.' },
  UNAUTHENTICATED: { status: 401, message: 'A valid service token is required.' },
  NOT_FOUND: { status: 404, message: 'Not found.' },
  ANCHOR_CONFLICT: { status: 409, message: 'This event is already anchored with different content.' },
  LEDGER_UNAVAILABLE: { status: 503, message: 'The ledger did not confirm the request.' },
} as const;

export type ProblemCode = keyof typeof PROBLEMS;

export class LedgerError extends Error {
  readonly code: ProblemCode;

  constructor(code: ProblemCode) {
    super(PROBLEMS[code].message);
    this.code = code;
  }
}

export const EVENT_ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;
const HASH = /^[0-9a-f]{64}$/;

function matches(pattern: RegExp): (value: unknown) => boolean {
  return (value) => typeof value === 'string' && pattern.test(value);
}

// The chaincode repeats these checks. Here they keep unexpected data away from the peers.
const FIELDS: Record<keyof LedgerRecord, (value: unknown) => boolean> = {
  eventId: matches(EVENT_ID),
  appRef: matches(HASH),
  seq: (value) => Number.isInteger(value) && Number(value) >= 1 && Number(value) <= 2 ** 31 - 1,
  eventType: matches(/^[A-Z][A-Z_]{0,63}$/),
  eventHash: matches(HASH),
  prevHash: matches(HASH),
  occurredAt: matches(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/),
  schemaVersion: (value) => value === 1,
};

export function parseRecord(body: string): LedgerRecord {
  let value: unknown;
  try {
    value = JSON.parse(body);
  } catch {
    throw new LedgerError('VALIDATION_ERROR');
  }
  if (typeof value !== 'object' || value === null) throw new LedgerError('VALIDATION_ERROR');
  const given = value as Record<string, unknown>;
  const names = Object.keys(FIELDS) as (keyof LedgerRecord)[];
  if (Object.keys(given).length !== names.length || !names.every((name) => FIELDS[name](given[name]))) {
    throw new LedgerError('VALIDATION_ERROR');
  }
  return given as unknown as LedgerRecord;
}

export function log(message: string, data: Record<string, unknown> = {}): void {
  console.log(JSON.stringify({ logger: 'ledger-service', message, ...data }));
}

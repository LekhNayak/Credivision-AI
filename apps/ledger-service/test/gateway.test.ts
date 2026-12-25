import assert from 'node:assert/strict';
import { test } from 'node:test';

import { status as grpcStatus } from '@grpc/grpc-js';
import { type Contract, GatewayError, StatusCode } from '@hyperledger/fabric-gateway';

import { FabricLedger } from '../src/gateway.ts';
import { LedgerError, type LedgerRecord } from '../src/ledger.ts';

const RECORD = { eventId: '0b8f6f0e-3c1a-4d53-9f5e-0a1b2c3d4e5f', seq: 1 } as LedgerRecord;
const json = (value: unknown) => new TextEncoder().encode(JSON.stringify(value));

function gatewayError(code: grpcStatus, detail = ''): GatewayError {
  const cause = Object.assign(new Error('rpc failed'), { code, details: '', metadata: undefined as never });
  return new GatewayError({ code, cause, details: detail ? [{ address: 'peer', mspId: 'Org2MSP', message: detail }] : [] });
}

/** A gateway whose answer at each step can be replaced. */
function fakeLedger(steps: { endorse?: unknown; submit?: unknown; status?: unknown; query?: unknown }) {
  const log: string[] = [];
  const step = (name: string, answer: unknown) => {
    log.push(name);
    if (answer instanceof Error) throw answer;
    return answer;
  };
  const contract = {
    newProposal: (name: string, options: { arguments: string[] }) => ({
      endorse: async () => {
        const result = step(`endorse ${name} ${options.arguments[0]}`, steps.endorse);
        return {
          getTransactionId: () => 'tx-now',
          getResult: () => json(result),
          submit: async () => {
            step('submit', steps.submit);
            return { getStatus: async () => step('status', steps.status) };
          },
        };
      },
    }),
    evaluateTransaction: async (name: string, argument: string) => step(`query ${name} ${argument}`, steps.query),
  } as unknown as Contract;
  return { ledger: new FabricLedger(contract, contract, 'credichannel'), log };
}

const NEW = { record: RECORD, txId: 'tx-now' };
const VALID = { successful: true, code: StatusCode.VALID };

async function failure(work: Promise<unknown>): Promise<string> {
  const error = await work.then(() => assert.fail('it reported success'), (reason: unknown) => reason);
  assert.ok(error instanceof LedgerError, String(error));
  return error.code;
}

test('LED-04 an anchor succeeds only after a VALID commit', async () => {
  const { ledger, log } = fakeLedger({ endorse: NEW, status: VALID });
  assert.deepEqual(await ledger.anchor(RECORD), { txId: 'tx-now', existing: false });
  assert.deepEqual(log, [`endorse AnchorEvent ${JSON.stringify(RECORD)}`, 'submit', 'status']);
});

test('LED-04 every invalid commit status is a failure', async () => {
  const codes = Object.values(StatusCode).filter((code) => typeof code === 'number' && code !== StatusCode.VALID);
  assert.ok(codes.includes(StatusCode.ENDORSEMENT_POLICY_FAILURE));
  for (const code of codes) {
    const { ledger } = fakeLedger({ endorse: NEW, status: { successful: false, code } });
    assert.equal(await failure(ledger.anchor(RECORD)), 'LEDGER_UNAVAILABLE');
  }
});

test('LED-04 a timeout at any step is a failure', async () => {
  const late = gatewayError(grpcStatus.DEADLINE_EXCEEDED);
  for (const steps of [{ endorse: late }, { endorse: NEW, submit: late }, { endorse: NEW, status: late }]) {
    assert.equal(await failure(fakeLedger(steps).ledger.anchor(RECORD)), 'LEDGER_UNAVAILABLE');
  }
});

test('section 12.5 a repeat returns the first transaction and submits nothing', async () => {
  const { ledger, log } = fakeLedger({ endorse: { record: RECORD, txId: 'tx-first' } });
  assert.deepEqual(await ledger.anchor(RECORD), { txId: 'tx-first', existing: true });
  assert.equal(log.length, 1);
});

test('section 12.5 chaincode refusals keep their meaning', async () => {
  const refusal = (text: string) => gatewayError(grpcStatus.ABORTED, `chaincode response 500, ${text}`);
  for (const [text, code] of [
    ['ANCHOR_CONFLICT: this event is already anchored', 'ANCHOR_CONFLICT'],
    ['INVALID_RECORD: the record does not match', 'VALIDATION_ERROR'],
    ['something else', 'LEDGER_UNAVAILABLE'],
  ] as const) {
    assert.equal(await failure(fakeLedger({ endorse: refusal(text) }).ledger.anchor(RECORD)), code);
  }
});

test('section 12.6 reading: found, missing and unreachable are three different answers', async () => {
  const found = fakeLedger({ query: json(RECORD) });
  assert.deepEqual(await found.ledger.get(RECORD.eventId), RECORD);
  assert.deepEqual(found.log, [`query GetAnchor ${RECORD.eventId}`]);
  const missing = gatewayError(grpcStatus.UNKNOWN, 'chaincode response 500, NOT_FOUND: no record has this event ID');
  assert.equal(await fakeLedger({ query: missing }).ledger.get(RECORD.eventId), null);
  // gRPC has its own NOT_FOUND, for example for an unknown channel. It says nothing about the record.
  for (const down of [grpcStatus.UNAVAILABLE, grpcStatus.NOT_FOUND].map((code) => gatewayError(code))) {
    assert.equal(await failure(fakeLedger({ query: down }).ledger.get(RECORD.eventId)), 'LEDGER_UNAVAILABLE');
  }
});

test('section 12.6 health tells an unreachable gateway from a missing channel', async () => {
  const health = (query: unknown) => fakeLedger({ query }).ledger.health();
  const channel = 'credichannel';
  assert.deepEqual(await health(json({})), { ok: true, gateway: true, channel });
  assert.deepEqual(await health(gatewayError(grpcStatus.UNAVAILABLE)), { ok: false, gateway: false, channel });
  assert.deepEqual(await health(gatewayError(grpcStatus.DEADLINE_EXCEEDED)), { ok: false, gateway: false, channel });
  assert.deepEqual(await health(gatewayError(grpcStatus.UNKNOWN)), { ok: false, gateway: true, channel });
});

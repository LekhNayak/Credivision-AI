import assert from 'node:assert/strict';
import type { Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import { after, beforeEach, test } from 'node:test';

import { type Ledger, LedgerError, type LedgerRecord } from '../src/ledger.ts';
import { createLedgerServer } from '../src/server.ts';

const TOKEN = 'test-token-that-is-long-enough-0123456789';
const RECORD: LedgerRecord = {
  eventId: '0b8f6f0e-3c1a-4d53-9f5e-0a1b2c3d4e5f',
  appRef: 'a'.repeat(64),
  seq: 2,
  eventType: 'DECISION_MADE',
  eventHash: 'b'.repeat(64),
  prevHash: 'c'.repeat(64),
  occurredAt: '2026-01-01T00:00:00.000Z',
  schemaVersion: 1,
};

let calls: string[] = [];
let ledger: Ledger;
beforeEach(() => {
  calls = [];
  ledger = {
    anchor: async (record) => {
      calls.push(`anchor ${record.eventId}`);
      return { txId: 'tx-1', existing: false };
    },
    get: async (eventId) => {
      calls.push(`get ${eventId}`);
      return eventId === RECORD.eventId ? RECORD : null;
    },
    health: async () => ({ ok: true, gateway: true, channel: 'credichannel' }),
  };
});

const server: Server = createLedgerServer(
  {
    anchor: (record) => ledger.anchor(record),
    get: (eventId) => ledger.get(eventId),
    health: () => ledger.health(),
  },
  TOKEN,
);
await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
const base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
after(() => {
  server.closeAllConnections();
  server.close();
});

async function send(method: string, path: string, body?: unknown, authorization = `Bearer ${TOKEN}`) {
  const response = await fetch(base + path, {
    method,
    headers: authorization ? { authorization } : {},
    ...(body === undefined ? {} : { body: typeof body === 'string' ? body : JSON.stringify(body) }),
  });
  return { status: response.status, body: (await response.json()) as Record<string, unknown> };
}

function code(reply: { body: Record<string, unknown> }): string {
  const error = reply.body['error'] as { code: string; message: string };
  assert.deepEqual(Object.keys(error).sort(), ['code', 'message']);
  return error.code;
}

test('LED-01 every route except health needs the service token', async () => {
  for (const authorization of ['', 'Bearer', 'Bearer wrong', `Basic ${TOKEN}`, `Bearer ${TOKEN}x`, TOKEN]) {
    for (const [method, path] of [['POST', '/anchors'], ['GET', `/anchors/${RECORD.eventId}`], ['GET', '/nope']] as const) {
      const reply = await send(method, path, method === 'POST' ? RECORD : undefined, authorization);
      assert.equal(reply.status, 401, `${authorization} ${path}`);
      assert.equal(code(reply), 'UNAUTHENTICATED');
    }
  }
  assert.deepEqual(calls, []);
  assert.equal((await send('GET', '/health', undefined, '')).status, 200);
});

test('LED-01 the service refuses to start without a real token', () => {
  assert.throws(() => createLedgerServer(ledger, ''), /LEDGER_SERVICE_TOKEN/);
  assert.throws(() => createLedgerServer(ledger, 'short'), /LEDGER_SERVICE_TOKEN/);
});

test('section 12.6 an anchor returns 201 with its receipt', async () => {
  const reply = await send('POST', '/anchors', RECORD);
  assert.deepEqual(reply, { status: 201, body: { txId: 'tx-1', existing: false } });
});

test('section 12.6 a record can be read, and a missing one is 404', async () => {
  assert.deepEqual(await send('GET', `/anchors/${RECORD.eventId}`), { status: 200, body: { ...RECORD } });
  const missing = await send('GET', '/anchors/1b8f6f0e-3c1a-4d53-9f5e-0a1b2c3d4e5f');
  assert.deepEqual([missing.status, code(missing)], [404, 'NOT_FOUND']);
});

test('section 12.4 anything but the exact record is refused before it reaches Fabric', async () => {
  const bad: unknown[] = [
    '', '{', '[]', 'null', '"text"', 'x'.repeat(100_000),
    { ...RECORD, fullName: 'Asha Rao' },
    { ...RECORD, seq: 0 }, { ...RECORD, seq: 1.5 }, { ...RECORD, seq: '2' },
    { ...RECORD, schemaVersion: 2 },
    { ...RECORD, eventId: 'not-a-uuid' }, { ...RECORD, eventId: RECORD.eventId.toUpperCase() },
    { ...RECORD, appRef: 'A'.repeat(64) }, { ...RECORD, eventHash: 'b'.repeat(63) }, { ...RECORD, prevHash: 7 },
    { ...RECORD, eventType: 'Asha Rao' }, { ...RECORD, occurredAt: 'yesterday' },
    ...Object.keys(RECORD).map((key) => ({ ...RECORD, [key]: undefined })),
  ];
  for (const body of bad) {
    const reply = await send('POST', '/anchors', body);
    assert.deepEqual([reply.status, code(reply)], [400, 'VALIDATION_ERROR'], JSON.stringify(body).slice(0, 80));
    assert.ok(!JSON.stringify(reply.body).includes('Asha'), 'the reply repeats rejected content');
  }
  assert.deepEqual(calls, []);
});

test('section 12.5 different content for the same event is 409', async () => {
  ledger.anchor = async () => {
    throw new LedgerError('ANCHOR_CONFLICT');
  };
  const reply = await send('POST', '/anchors', RECORD);
  assert.deepEqual([reply.status, code(reply)], [409, 'ANCHOR_CONFLICT']);
});

test('LED-04 an unreachable ledger and an unexpected failure are both 503', async () => {
  for (const failure of [new LedgerError('LEDGER_UNAVAILABLE'), new Error('secret detail')]) {
    ledger.anchor = ledger.get = async () => {
      throw failure;
    };
    for (const reply of [await send('POST', '/anchors', RECORD), await send('GET', `/anchors/${RECORD.eventId}`)]) {
      assert.deepEqual([reply.status, code(reply)], [503, 'LEDGER_UNAVAILABLE']);
      assert.ok(!JSON.stringify(reply.body).includes('secret'));
    }
  }
});

test('section 12.6 health is 503 when the gateway or the channel does not answer', async () => {
  assert.deepEqual(await send('GET', '/health'), {
    status: 200, body: { ok: true, gateway: true, channel: 'credichannel' },
  });
  ledger.health = async () => ({ ok: false, gateway: false, channel: 'credichannel' });
  assert.deepEqual(await send('GET', '/health'), {
    status: 503, body: { ok: false, gateway: false, channel: 'credichannel' },
  });
});

test('section 12.5 there is no route that changes or removes a record', async () => {
  for (const method of ['PUT', 'PATCH', 'DELETE']) {
    assert.equal((await send(method, `/anchors/${RECORD.eventId}`)).status, 404);
  }
});

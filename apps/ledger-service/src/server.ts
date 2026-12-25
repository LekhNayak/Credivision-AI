import { createHash, timingSafeEqual } from 'node:crypto';
import { createServer, type IncomingMessage, type Server } from 'node:http';

import { EVENT_ID, type Ledger, LedgerError, log, parseRecord, type ProblemCode, PROBLEMS } from './ledger.ts';

const MAX_BODY_BYTES = 4096; // a record is about 420 bytes

type Reply = [status: number, body: unknown];

function sha256(text: string): Buffer {
  return createHash('sha256').update(text).digest();
}

/** The three endpoints of contracts/ledger.openapi.yaml. Everything except health needs the token (LED-01). */
export function createLedgerServer(ledger: Ledger, token: string): Server {
  if (token.length < 32) throw new Error('LEDGER_SERVICE_TOKEN must have at least 32 characters');
  const expected = sha256(`Bearer ${token}`);

  async function route(request: IncomingMessage): Promise<Reply> {
    const call = `${request.method} ${request.url}`;
    if (call === 'GET /health') {
      const health = await ledger.health();
      return [health.ok ? 200 : 503, health];
    }
    // Equal-length digests let the comparison take the same time for every wrong token.
    if (!timingSafeEqual(sha256(request.headers.authorization ?? ''), expected)) {
      throw new LedgerError('UNAUTHENTICATED');
    }
    if (call === 'POST /anchors') {
      return [201, await ledger.anchor(parseRecord(await readBody(request)))];
    }
    const eventId = call.startsWith('GET /anchors/') ? call.slice('GET /anchors/'.length) : '';
    const record = EVENT_ID.test(eventId) ? await ledger.get(eventId) : null;
    if (record === null) throw new LedgerError('NOT_FOUND');
    return [200, record];
  }

  return createServer((request, response) => {
    route(request)
      .catch((error: unknown): Reply => {
        if (!(error instanceof LedgerError)) log('unexpected failure', { name: (error as Error)?.name });
        const code: ProblemCode = error instanceof LedgerError ? error.code : 'LEDGER_UNAVAILABLE';
        const { status, message } = PROBLEMS[code];
        return [status, { error: { code, message } }];
      })
      .then(([status, body]) => {
        response.writeHead(status, { 'content-type': 'application/json' }).end(JSON.stringify(body));
      });
  });
}

async function readBody(request: IncomingMessage): Promise<string> {
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of request.iterator({ destroyOnReturn: false }) as AsyncIterable<Buffer>) {
    size += chunk.length;
    if (size > MAX_BODY_BYTES) throw new LedgerError('VALIDATION_ERROR');
    chunks.push(chunk);
  }
  return Buffer.concat(chunks).toString('utf8');
}

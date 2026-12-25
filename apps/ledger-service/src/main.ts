import { existsSync } from 'node:fs';
import { join, resolve } from 'node:path';

import { connectGateway, fabricLedger } from './gateway.ts';
import { log } from './ledger.ts';
import { createLedgerServer } from './server.ts';

const ROOT = resolve(import.meta.dirname, '../../..');
if (existsSync(join(ROOT, '.env'))) process.loadEnvFile(join(ROOT, '.env')); // never replaces set values

const orgPath =
  process.env['FABRIC_ORG_PATH'] ||
  join(ROOT, 'infra/fabric/fabric-samples/test-network/organizations/peerOrganizations/org1.example.com');
if (!existsSync(orgPath)) {
  console.error(`No Fabric identity in ${orgPath}. Run "make fabric-up" and "make fabric-deploy" first.`);
  process.exit(1);
}

const url = new URL(process.env['LEDGER_SERVICE_URL'] || 'http://127.0.0.1:8200');
const gateway = connectGateway(orgPath, process.env['FABRIC_PEER_ENDPOINT'] || '127.0.0.1:7051');
createLedgerServer(fabricLedger(gateway), process.env['LEDGER_SERVICE_TOKEN'] ?? '').listen(
  Number(url.port || 80),
  url.hostname,
  () => log('listening', { url: url.origin }),
);

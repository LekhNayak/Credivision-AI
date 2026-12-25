/** Checks against the running local network. Skipped when it is not up (make fabric-up, make fabric-deploy). */
import assert from 'node:assert/strict';
import { randomBytes, randomUUID } from 'node:crypto';
import { connect as openSocket } from 'node:net';
import { join, resolve } from 'node:path';
import { after, describe, test } from 'node:test';

import { StatusCode } from '@hyperledger/fabric-gateway';
import { common, msp, peer } from '@hyperledger/fabric-protos';

import { CHAINCODE, CHANNEL, connectGateway, fabricLedger } from '../src/gateway.ts';
import { LedgerError, type LedgerRecord } from '../src/ledger.ts';

const ENDPOINT = process.env['FABRIC_PEER_ENDPOINT'] || '127.0.0.1:7051';
const ORG_PATH =
  process.env['FABRIC_ORG_PATH'] ||
  join(
    resolve(import.meta.dirname, '../../..'),
    'infra/fabric/fabric-samples/test-network/organizations/peerOrganizations/org1.example.com',
  );

const running = await new Promise<boolean>((resolve) => {
  const [host, port] = ENDPOINT.split(':');
  const socket = openSocket({ host: host!, port: Number(port), timeout: 300 });
  const finish = (answer: boolean) => () => {
    socket.destroy();
    resolve(answer);
  };
  socket.once('connect', finish(true)).once('error', finish(false)).once('timeout', finish(false));
});

function record(changes: Partial<LedgerRecord> = {}): LedgerRecord {
  const hex = () => randomBytes(32).toString('hex');
  return {
    eventId: randomUUID(), appRef: hex(), seq: 1, eventType: 'DECISION_MADE',
    eventHash: hex(), prevHash: hex(), occurredAt: '2026-01-01T00:00:00.000Z', schemaVersion: 1,
    ...changes,
  };
}

describe('real Fabric network', { skip: running ? false : 'the Fabric network is not running' }, () => {
  if (!running) return;
  const gateway = connectGateway(ORG_PATH, ENDPOINT);
  const network = gateway.getNetwork(CHANNEL);
  const ledger = fabricLedger(gateway);
  after(() => gateway.close());

  /** The organisations whose endorsements are inside a committed transaction, read back from the ledger. */
  async function committed(txId: string) {
    const bytes = await network.getContract('qscc').evaluateTransaction('GetTransactionByID', CHANNEL, txId);
    const processed = peer.ProcessedTransaction.deserializeBinary(bytes);
    const payload = common.Payload.deserializeBinary(processed.getTransactionenvelope()!.getPayload_asU8());
    const action = peer.Transaction.deserializeBinary(payload.getData_asU8()).getActionsList()[0]!;
    const endorsements = peer.ChaincodeActionPayload.deserializeBinary(action.getPayload_asU8())
      .getAction()!
      .getEndorsementsList();
    return {
      code: processed.getValidationcode(),
      endorsers: endorsements
        .map((e) => msp.SerializedIdentity.deserializeBinary(e.getEndorser_asU8()).getMspid())
        .sort(),
    };
  }

  test('LED-02 the committed endorsement policy needs a peer of both organisations', async () => {
    const query = new peer.lifecycle.QueryChaincodeDefinitionArgs();
    query.setName(CHAINCODE);
    const bytes = await network.getContract('_lifecycle').evaluate('QueryChaincodeDefinition', {
      arguments: [query.serializeBinary()],
    });
    const definition = peer.lifecycle.QueryChaincodeDefinitionResult.deserializeBinary(bytes);
    const policy = peer.ApplicationPolicy.deserializeBinary(definition.getValidationParameter_asU8()).getSignaturePolicy()!;
    const rule = policy.getRule()!.getNOutOf()!;
    const principals = policy.getIdentitiesList().map((identity) => {
      const role = msp.MSPRole.deserializeBinary(identity.getPrincipal_asU8());
      return [role.getMspIdentifier(), role.getRole()];
    });
    assert.equal(rule.getN(), 2);
    assert.deepEqual(rule.getRulesList().map((r) => r.getSignedBy()), [0, 1]);
    assert.deepEqual(principals, [
      ['Org1MSP', msp.MSPRole.MSPRoleType.PEER],
      ['Org2MSP', msp.MSPRole.MSPRoleType.PEER],
    ]);
  });

  test('LED-02 an anchored record carries both endorsements in the committed transaction', async (t) => {
    const event = record();
    const receipt = await ledger.anchor(event);
    assert.equal(receipt.existing, false);
    const transaction = await committed(receipt.txId);
    t.diagnostic(`transaction ${receipt.txId} endorsed by ${transaction.endorsers.join(' and ')}`);
    assert.deepEqual(transaction, { code: StatusCode.VALID, endorsers: ['Org1MSP', 'Org2MSP'] });
    assert.deepEqual(await ledger.get(event.eventId), event);
  });

  test('LED-02 a transaction endorsed by one organisation is rejected and stores nothing', async (t) => {
    const event = record();
    for (const only of ['Org1MSP', 'Org2MSP']) {
      const proposal = network.getContract(CHAINCODE).newProposal('AnchorEvent', {
        arguments: [JSON.stringify(event)],
        endorsingOrganizations: [only],
      });
      const commit = await (await proposal.endorse()).submit();
      const status = await commit.getStatus();
      assert.deepEqual([status.successful, status.code], [false, StatusCode.ENDORSEMENT_POLICY_FAILURE]);
      const transaction = await committed(commit.getTransactionId());
      t.diagnostic(`transaction ${commit.getTransactionId()} endorsed by ${transaction.endorsers} got code ${transaction.code}`);
      assert.deepEqual(transaction, { code: StatusCode.ENDORSEMENT_POLICY_FAILURE, endorsers: [only] });
    }
    assert.equal(await ledger.get(event.eventId), null);
  });

  test('section 12.5 a duplicate returns the first transaction, and different content conflicts', async () => {
    const event = record();
    const first = await ledger.anchor(event);
    assert.deepEqual(await ledger.anchor(event), { txId: first.txId, existing: true });
    for (const changed of [{ ...event, eventHash: 'f'.repeat(64) }, { ...event, eventId: randomUUID() }]) {
      await assert.rejects(ledger.anchor(changed), (error) => error instanceof LedgerError && error.code === 'ANCHOR_CONFLICT');
    }
    assert.deepEqual(await ledger.get(event.eventId), event);
  });

  test('section 12.5 two writers of the same event store it once', async () => {
    const event = record();
    const results = await Promise.allSettled([ledger.anchor(event), ledger.anchor(event)]);
    const receipts = results.flatMap((r) => (r.status === 'fulfilled' ? [r.value] : []));
    assert.ok(receipts.length >= 1);
    const again = await ledger.anchor(event);
    assert.equal(again.existing, true);
    for (const receipt of receipts) assert.equal(receipt.txId, again.txId);
  });

  test('section 12.5 records of one application come back in sequence order', async () => {
    const appRef = randomBytes(32).toString('hex');
    await Promise.all([10, 2, 9].map((seq) => ledger.anchor(record({ appRef, seq }))));
    const bytes = await network.getContract(CHAINCODE).evaluateTransaction('ListByApplication', appRef);
    const rows = JSON.parse(new TextDecoder().decode(bytes)) as LedgerRecord[];
    assert.deepEqual(rows.map((row) => row.seq), [2, 9, 10]);
  });

  test('section 12.5 the peers know no function that changes or removes a record', async () => {
    for (const name of ['UpdateAnchor', 'DeleteAnchor', 'DelState']) {
      await assert.rejects(network.getContract(CHAINCODE).evaluateTransaction(name, randomUUID()));
    }
  });

  test('section 12.6 health answers, and a missing record is null', async () => {
    assert.deepEqual(await ledger.health(), { ok: true, gateway: true, channel: CHANNEL });
    assert.equal(await ledger.get(randomUUID()), null);
  });
});

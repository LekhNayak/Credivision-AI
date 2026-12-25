import { createPrivateKey } from 'node:crypto';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { Client, credentials, status as grpcStatus } from '@grpc/grpc-js';
import { connect, type Contract, type Gateway, GatewayError, hash, signers } from '@hyperledger/fabric-gateway';

import { type AnchorReceipt, type Health, type Ledger, LedgerError, type LedgerRecord, log } from './ledger.ts';

export const CHANNEL = 'credichannel';
export const CHAINCODE = 'credivision-anchor';
const MSP_ID = 'Org1MSP'; // LenderOrg submits. AuditorOrg must endorse too (LED-02)
const PEER_HOST = 'peer0.org1.example.com';

const utf8 = new TextDecoder();

export class FabricLedger implements Ledger {
  private readonly anchors: Contract;
  private readonly system: Contract;
  private readonly channel: string;

  constructor(anchors: Contract, system: Contract, channel: string) {
    this.anchors = anchors;
    this.system = system;
    this.channel = channel;
  }

  async anchor(record: LedgerRecord): Promise<AnchorReceipt> {
    try {
      // No organisations are named, so the gateway asks everyone the endorsement policy needs.
      const proposal = this.anchors.newProposal('AnchorEvent', { arguments: [JSON.stringify(record)] });
      const transaction = await proposal.endorse();
      const txId = transaction.getTransactionId();
      const stored = JSON.parse(utf8.decode(transaction.getResult())) as { txId: string };
      // Both peers returned an anchor that is already committed, so there is nothing to submit.
      if (stored.txId !== txId) return { txId: stored.txId, existing: true };
      const commit = await transaction.submit();
      const status = await commit.getStatus();
      if (status.successful) return { txId, existing: false };
      log('commit refused', { txId, validationCode: status.code });
    } catch (error) {
      throw translate(error);
    }
    throw new LedgerError('LEDGER_UNAVAILABLE');
  }

  async get(eventId: string): Promise<LedgerRecord | null> {
    try {
      return JSON.parse(utf8.decode(await this.anchors.evaluateTransaction('GetAnchor', eventId))) as LedgerRecord;
    } catch (error) {
      const problem = translate(error);
      if (problem.code === 'NOT_FOUND') return null;
      throw problem;
    }
  }

  async health(): Promise<Health> {
    try {
      await this.system.evaluateTransaction('GetChainInfo', this.channel);
      return { ok: true, gateway: true, channel: this.channel };
    } catch (error) {
      const code = error instanceof GatewayError ? error.code : grpcStatus.UNAVAILABLE;
      const gateway = code !== grpcStatus.UNAVAILABLE && code !== grpcStatus.DEADLINE_EXCEEDED;
      return { ok: false, gateway, channel: this.channel };
    }
  }
}

/** Only the chaincode can refuse a record. Everything else means the ledger did not confirm it. */
function translate(error: unknown): LedgerError {
  if (error instanceof GatewayError) {
    const text = [error.message, ...error.details.map((detail) => detail.message)].join('\n');
    const refusal = /chaincode response 500, (ANCHOR_CONFLICT|INVALID_RECORD|NOT_FOUND):/.exec(text)?.[1];
    if (refusal === 'ANCHOR_CONFLICT' || refusal === 'NOT_FOUND') return new LedgerError(refusal);
    if (refusal === 'INVALID_RECORD') return new LedgerError('VALIDATION_ERROR');
    log('gateway failure', { grpc: grpcStatus[error.code], details: error.details.map((d) => `${d.mspId}: ${d.message}`) });
  } else {
    log('gateway failure', { name: (error as Error)?.name });
  }
  return new LedgerError('LEDGER_UNAVAILABLE');
}

/** Connect as the test network's User1. `orgPath` is the organisation folder that Fabric's CA scripts write. */
export function connectGateway(orgPath: string, endpoint: string): Gateway {
  const tlsRoot = readFileSync(join(orgPath, 'tlsca', 'tlsca.org1.example.com-cert.pem'));
  const msp = join(orgPath, 'users', 'User1@org1.example.com', 'msp');
  const within = (milliseconds: number) => () => ({ deadline: Date.now() + milliseconds });
  return connect({
    client: new Client(endpoint, credentials.createSsl(tlsRoot), {
      'grpc.ssl_target_name_override': PEER_HOST,
      'grpc.max_reconnect_backoff_ms': 5_000, // the default waits up to two minutes after an outage
    }),
    identity: { mspId: MSP_ID, credentials: onlyFile(join(msp, 'signcerts')) },
    signer: signers.newPrivateKeySigner(createPrivateKey(onlyFile(join(msp, 'keystore')))),
    hash: hash.sha256,
    evaluateOptions: within(5_000),
    endorseOptions: within(10_000), // the first call may have to start the chaincode container
    submitOptions: within(5_000),
    commitStatusOptions: within(10_000),
  });
}

function onlyFile(folder: string): Buffer {
  const [name] = readdirSync(folder);
  if (name === undefined) throw new Error(`${folder} is empty`);
  return readFileSync(join(folder, name));
}

export function fabricLedger(gateway: Gateway): FabricLedger {
  const network = gateway.getNetwork(CHANNEL);
  return new FabricLedger(network.getContract(CHAINCODE), network.getContract('qscc'), CHANNEL);
}

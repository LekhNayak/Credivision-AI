# T1-E: Hyperledger Fabric ledger (2026-12-26)

**Requirement IDs with passing tests:** LED-01 to LED-06, and sections 12.4, 12.5, 12.6 and 12.7. LED-02 to LED-06 were also checked against a real local network, not only the fake.

**Gate**

| Check | Result |
|---|---|
| Both organisations endorse a real transaction | Pass |
| Duplicate and conflicting duplicate | Pass |
| Offline recovery | Pass: ledger service stopped, auditor's peer stopped, gateway peer stopped |
| Tamper | Pass: `TAMPERED` with the first bad sequence |

## Evidence from the real network

| What | Observed |
|---|---|
| Committed endorsement policy, read back from the channel | Both of `Org1MSP` peer and `Org2MSP` peer (2 of 2) |
| Endorsed by both | Transaction `1003d76b4f0395a7c3db5f6375a730443ad22e7390c6847343d81fb65f032ebe` is `VALID`. Its endorsers in the committed block are `Org1MSP` and `Org2MSP` |
| Endorsed by the lender only | Transaction `296d3e0fc29be6b103f59202c11573b49c60bf180d0826b6b99586a5b3dc67c6`: code 10, `ENDORSEMENT_POLICY_FAILURE`. Nothing was stored |
| Endorsed by the auditor only | Transaction `016321389410190eecd88728cdc57878cda69f58e202ecdb40581ca10c379c9f`: same result |
| Auditor's peer stopped | `503` in 0.05 s, record absent. `201` within about 6 s of starting the peer again (checked by hand) |
| Network stopped and started again | Old records are still there, and all network tests pass |

These transactions no longer exist, because `fabric-down` deletes the ledger. Every run of the network tests creates new ones and prints them.

## Commands and results (Windows 11, Docker Desktop, Git Bash, no WSL distribution)

| Command | Result |
|---|---|
| `go vet ./...` and `go test ./...` in `chaincode/credivision-anchor` | Pass |
| `pnpm lint` and `pnpm test` in `apps/ledger-service` | Exit 0. 24 tests pass with the network up. With it down, 16 pass and the 8 network tests are skipped |
| `uv run ruff check`, `ruff format --check`, `uv run mypy app` | Exit 0 |
| `uv run pytest -n 2`, with the network up | 870 passed in 301 s, 34 of them from this task. With the network down, 4 of those are skipped |
| 14 deliberate bugs, one at a time: 9 in the outbox, 5 in the chaincode | Each one makes a test fail. The jitter test missed one at first and was tightened |

## Start it again

| Step | Time measured here |
|---|---|
| `make fabric-up` | 73 s. The first run took 3 min 13 s, because it also downloads 170 MB. Docker images (about 2.1 GB) were pulled before that and are not in this time |
| `make fabric-deploy` | 7 min on a new network, because each peer compiles the chaincode. 63 s when repeated |
| `cd apps/ledger-service && pnpm dev` | About 1 s. It listens on 127.0.0.1:8200 |
| Set `LEDGER_BACKEND=fabric` in `.env`, then restart the API and the worker | |
| `make fabric-down` | 17 to 25 s |

- **Memory:** 150 MB idle and up to 265 MB in use, for eight containers. The chaincode build was not measured.
- `fabric-up` and `fabric-deploy` are safe to repeat. After a reboot, `fabric-up` starts the existing network with its data.
- `fabric-down` deletes the ledger but keeps the downloads. It removes only this project's containers, volumes, network and chaincode images. Docker's lists before and after show nothing else removed.

## Pinned versions

Fabric 2.5.17, Fabric CA 1.5.24, fabric-samples `5789681b`, jq 1.8.2. The downloads are checked against pinned hashes; the Docker images are pinned by tag only. Go chaincode: `fabric-contract-api-go/v2` 2.2.4, which needs Go 1.26.7; Go downloads that by itself. Service: `@hyperledger/fabric-gateway` 1.13.0, `@grpc/grpc-js` 1.14.7.

## Choices where the SDD left room

1. **`AnchorEvent` also refuses a second event for an anchored sequence number.** Otherwise a forged event with a new ID could be anchored in place of the real one.
2. **The first transaction ID is stored with the record**, so a repeat returns it, as the contract asks. It costs no second transaction.
3. **Ten attempts span about 30 minutes on average** (waits of 5 s doubling to 21 min, with jitter). A longer outage leaves rows `FAILED` until an admin retries.
4. **An event waits for the earlier pending events of its own application.** Other applications don't wait. A `FAILED` event no longer holds back the ones after it.
5. **`fabric.py down` does not call `network.sh down`**, which removes every Fabric container on the machine, whoever owns it.
6. **All Fabric ports are bound to 127.0.0.1.** The sample opens them to the local network.

## Gaps

- `UNVERIFIED`: the API and the worker running as processes with `LEDGER_BACKEND=fabric`. The tests call the same functions with the real client, service and network, but journeys 9 and 10 belong to T2.
- `UNVERIFIED`: Linux and CI. The script has pinned Linux downloads, but it only ran on Windows.
- Anchors go out one at a time, at about 2.2 s each.
- One person controls both organisations here, so this shows the design and not real independence (section 12.1).
- Requests for other owners are in `docs/handoffs.md`.
